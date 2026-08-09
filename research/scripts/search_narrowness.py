"""Search the nested FEN sample and checkpoint objective narrowness (`k`)."""

from __future__ import annotations

import argparse
import atexit
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import polars as pl

from swindlefish.cache import EvalCache
from swindlefish.engines.stockfish import StockfishEngine
from swindlefish.narrowness import (
    SEARCH_DEPTH,
    SEARCH_MULTIPV,
    SearchIdentity,
    count_holding_moves,
    file_sha256,
    load_checkpoint,
    rewrite_checkpoint,
    validate_pilot_report,
    validate_resume,
    write_search_manifest,
)

_ENGINE: StockfishEngine | None = None
_CACHE: EvalCache | None = None
_DEPTH = SEARCH_DEPTH
_MULTIPV = SEARCH_MULTIPV


def _close_worker() -> None:
    global _ENGINE, _CACHE
    if _ENGINE is not None:
        _ENGINE.close()
        _ENGINE = None
    if _CACHE is not None:
        _CACHE.close()
        _CACHE = None


def _init_worker(engine_command: str, cache_path: str, depth: int, multipv: int) -> None:
    global _ENGINE, _CACHE, _DEPTH, _MULTIPV
    _CACHE = EvalCache(cache_path)
    _ENGINE = StockfishEngine(command=engine_command, cache=_CACHE)
    _DEPTH = depth
    _MULTIPV = multipv
    atexit.register(_close_worker)


def _search_one(task: tuple[int, str]) -> dict[str, object]:
    sample_row_id, fen = task
    assert _ENGINE is not None
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            candidates = _ENGINE.candidates(chess.Board(fen), multipv=_MULTIPV, depth=_DEPTH)
            if not candidates:
                raise RuntimeError("engine returned no candidates")
            return {
                "sample_row_id": sample_row_id,
                "k": count_holding_moves(candidates),
                "candidate_count": len(candidates),
                "error": None,
            }
        except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
            last_error = exc
            if attempt == 0:
                _ENGINE.restart()
    assert last_error is not None
    return {
        "sample_row_id": sample_row_id,
        "k": None,
        "candidate_count": None,
        "error": f"{type(last_error).__name__}: {last_error}",
    }


def _authorize_full_scope(pilot_report: Path, identity: SearchIdentity) -> None:
    try:
        validate_pilot_report(pilot_report, identity)
    except ValueError as exc:
        raise SystemExit(f"full search refused: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/narrowness_sample.parquet"))
    parser.add_argument("--checkpoint", type=Path, default=Path("data/narrowness_search.jsonl"))
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/narrowness_search_manifest.json"),
    )
    parser.add_argument("--cache", type=Path, default=Path("data/eval_cache.sqlite"))
    parser.add_argument("--engine", default="stockfish")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--depth", type=int, default=SEARCH_DEPTH)
    parser.add_argument("--multipv", type=int, default=SEARCH_MULTIPV)
    parser.add_argument("--scope", choices=("pilot", "full"), default="pilot")
    parser.add_argument(
        "--pilot-report",
        type=Path,
        default=Path("data/narrowness_pilot_report.json"),
    )
    args = parser.parse_args()

    if args.depth != SEARCH_DEPTH or args.multipv != SEARCH_MULTIPV:
        parser.error("narrowness evidence requires depth 12 / MultiPV 20")
    if args.workers < 1:
        parser.error("--workers must be positive")
    if not args.input.exists():
        raise SystemExit(f"sample not found: {args.input}")

    identity = SearchIdentity(
        input_sha256=file_sha256(args.input), depth=args.depth, multipv=args.multipv
    )
    if args.manifest.exists():
        validate_resume(args.manifest, identity)
    else:
        if args.checkpoint.exists() and args.checkpoint.stat().st_size:
            raise SystemExit("checkpoint exists without a search identity manifest")
        write_search_manifest(args.manifest, identity)
    if args.scope == "full":
        _authorize_full_scope(args.pilot_report, identity)

    frame = pl.read_parquet(args.input, columns=["sample_row_id", "fen", "is_pilot"])
    if args.scope == "pilot":
        frame = frame.filter(pl.col("is_pilot"))

    completed = load_checkpoint(args.checkpoint)
    successes = {key: row for key, row in completed.items() if row.get("error") is None}
    if len(successes) != len(completed):
        rewrite_checkpoint(args.checkpoint, successes)
        print(f"retrying {len(completed) - len(successes):,} prior errors", file=sys.stderr)

    tasks = [
        (int(row["sample_row_id"]), str(row["fen"]))
        for row in frame.iter_rows(named=True)
        if int(row["sample_row_id"]) not in successes
    ]
    print(
        f"scope={args.scope}: {frame.height:,} rows, {len(successes):,} resumed, "
        f"{len(tasks):,} pending",
        file=sys.stderr,
    )

    args.checkpoint.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    if tasks:
        with (
            ProcessPoolExecutor(
                max_workers=args.workers,
                initializer=_init_worker,
                initargs=(str(args.engine), str(args.cache), args.depth, args.multipv),
            ) as executor,
            args.checkpoint.open("a") as sink,
        ):
            for index, result in enumerate(executor.map(_search_one, tasks), start=1):
                sink.write(json.dumps(result, separators=(",", ":")) + "\n")
                sink.flush()
                if index % 500 == 0:
                    elapsed = time.monotonic() - started
                    rate = index / elapsed if elapsed else 0.0
                    remaining = (len(tasks) - index) / rate if rate else 0.0
                    print(
                        f"  {index:,}/{len(tasks):,} new ({rate:.2f}/s, "
                        f"~{remaining / 60:.1f} min left)",
                        file=sys.stderr,
                    )

    final = load_checkpoint(args.checkpoint)
    selected_ids = set(frame["sample_row_id"].to_list())
    missing = selected_ids - set(final)
    errors = [row for key, row in final.items() if key in selected_ids and row.get("error")]
    if missing or errors:
        print(
            f"search incomplete: {len(missing):,} missing, {len(errors):,} errors",
            file=sys.stderr,
        )
        return 1

    elapsed = time.monotonic() - started
    print(f"complete: {len(selected_ids):,} rows ({len(tasks):,} new) in {elapsed / 60:.1f} min")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
