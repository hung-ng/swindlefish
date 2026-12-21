"""Re-score off-corpus positions with Stockfish 16 NNUE for Plan 001 v3.2 G8 and G9.

Lichess evals from autumn 2026 are on Stockfish 19's scale, about 1.25 times the
Stockfish 16 scale the app searches with and v3.2 is fitted on (Plan 001, eval-scale
result). So December's rows are scored afresh: a uniform sample (seed 0) of the
month, each FEN searched by Stockfish 16 at the app's settings, with the Lichess
eval kept beside it and used for nothing in the gates.

Steps (from research/):
    uv run python scripts/rescore_sf16.py sample \\
        --month-file ../data/positions_v3_2026-12.parquet --out ../data/v32dec_sample.parquet
    SHARD=i/4 uv run python scripts/rescore_sf16.py run --sample ../data/v32dec_sample.parquet \\
        --engine /path/to/stockfish16 --out ../data/v32dec_evals_i.jsonl     # i = 0..3
    uv run python scripts/rescore_sf16.py apply --sample ../data/v32dec_sample.parquet \\
        --evals '../data/v32dec_evals_*.jsonl' --out ../data/positions_v32dec_2026-12.parquet

Place nn-5af11540bbfe.nnue beside the executable. A resume requires the same sample,
engine binary, network, FEN and search settings. Use new paths for legacy shards.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
from pathlib import Path

import chess
import chess.engine
import polars as pl

# Pre-registered 2026-12-12. Changing any of these changes what is being tested.
SAMPLE_ROWS = 100_000
SAMPLE_SEED = 0
DEPTH = 12
MULTIPV = 20
HASH_MB = 16
MATE_CP = 10_000
EXPECTED_ENGINE = "Stockfish 16"
NETWORK = "nn-5af11540bbfe.nnue"
NETWORK_SHA = "5af11540bbfefcb54e38c5dd000cab4b469dfa7599a1d55be5d2722c20a8929b"


def score_to_row(score: chess.engine.Score) -> tuple[int, bool]:
    """Side-to-move score as the dataset stores it: centipawns, or +/-10000 for mate."""
    mate = score.mate()
    if mate is not None:
        return (MATE_CP if mate > 0 else -MATE_CP), True
    return int(score.score()), False


def sample_rows(frame: pl.DataFrame, n: int = SAMPLE_ROWS, seed: int = SAMPLE_SEED) -> pl.DataFrame:
    """A uniform, seeded draw of `n` rows, or every row if the month has fewer."""
    return frame.sample(n=min(n, frame.height), seed=seed)


def apply_rescore(frame: pl.DataFrame, evals: dict[str, tuple[int, bool]]) -> pl.DataFrame:
    """Swap in the engine evals by `key`, keeping the Lichess values in their own columns."""
    pairs = [evals[k] for k in frame["key"].to_list()]
    return frame.with_columns(
        pl.col("eval_cp").alias("lichess_eval_cp"),
        pl.col("is_mate").alias("lichess_is_mate"),
    ).with_columns(
        pl.Series("eval_cp", [p[0] for p in pairs], dtype=frame["eval_cp"].dtype),
        pl.Series("is_mate", [p[1] for p in pairs], dtype=frame["is_mate"].dtype),
    )


def _sample(month_file: Path, out: Path) -> None:
    frame = pl.read_parquet(month_file).filter(pl.col("fen").is_not_null())
    drawn = sample_rows(frame).with_columns(
        (pl.col("game_id").cast(pl.Utf8) + ":" + pl.col("ply").cast(pl.Utf8)).alias("key")
    )
    if drawn["key"].n_unique() != drawn.height:
        raise ValueError("duplicate game_id:ply keys in the sample")
    drawn.write_parquet(out)
    print(f"wrote {drawn.height} rows to {out}")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _settings(sample: Path, binary: str) -> dict:
    return dict(
        sample=_digest(sample),
        engine=EXPECTED_ENGINE,
        binary=binary,
        network=NETWORK_SHA,
        threads=1,
        hash_mb=HASH_MB,
        depth=DEPTH,
        multipv=MULTIPV,
    )


def _read(paths, sample, rows, binary=None):
    expected = dict(rows)
    if len(expected) != len(rows):
        raise ValueError("Duplicate sample key")
    scores = {}
    settings = None
    for path in paths:
        with path.open() as source:
            for line in source:
                e = json.loads(line)
                if settings is None:
                    binary = binary or e.get("settings", {}).get("binary")
                    if not binary or len(binary) != 64:
                        raise ValueError("Unversioned shard")
                    settings = _settings(sample, binary)
                key = e.get("key")
                if (
                    key in scores
                    or key not in expected
                    or e.get("fen") != expected[key]
                    or e.get("settings") != settings
                    or e.get("depth") != DEPTH
                    or type(e.get("eval_cp")) is not int
                    or type(e.get("is_mate")) is not bool
                ):
                    raise ValueError(f"Duplicate or mismatched evaluation for {key}")
                scores[key] = (e["eval_cp"], e["is_mate"])
    return scores


def _run(sample: Path, engine_path: str, out: Path) -> None:
    rows = pl.read_parquet(sample, columns=["key", "fen"]).rows()
    shard = os.environ.get("SHARD")
    if shard:
        i, n = (int(x) for x in shard.split("/"))
        if not 0 <= i < n:
            raise ValueError("Invalid shard")
        rows = rows[i::n]
    path = Path(engine_path).resolve()
    net = path.with_name(NETWORK)
    if _digest(net) != NETWORK_SHA:
        raise ValueError("Wrong Stockfish 16 network")
    settings = _settings(sample, _digest(path))
    done = _read([out] if out.exists() else [], sample, rows, settings["binary"])
    with chess.engine.SimpleEngine.popen_uci([str(path)]) as engine:
        if engine.id.get("name") != EXPECTED_ENGINE:
            raise ValueError(f"Expected {EXPECTED_ENGINE}, got {engine.id}")
        engine.configure({"Threads": 1, "Hash": HASH_MB, "Use NNUE": True, "EvalFile": str(net)})
        with out.open("a") as fh:
            for key, fen in rows:
                if key in done:
                    continue
                board = chess.Board(fen)
                info = engine.analyse(
                    board, chess.engine.Limit(depth=DEPTH), multipv=MULTIPV, game=object()
                )
                count = min(MULTIPV, board.legal_moves.count())
                if not count or len(info) != count or any(x.get("depth") != DEPTH for x in info):
                    raise ValueError(f"Incomplete search for {key}")
                cp, mate = score_to_row(info[0]["score"].relative)
                record = dict(
                    key=key, fen=fen, settings=settings, depth=DEPTH, eval_cp=cp, is_mate=mate
                )
                print(json.dumps(record), file=fh, flush=True)


def _apply(sample: Path, evals_glob: str, out: Path) -> None:
    frame = pl.read_parquet(sample)
    paths = [Path(p) for p in sorted(glob.glob(evals_glob))]
    scores = _read(paths, sample, frame.select("key", "fen").rows())
    if len(scores) != frame.height:
        raise ValueError("Missing evaluations")
    frame = apply_rescore(frame, scores).with_columns(
        pl.lit(_digest(sample)).alias("sf16_sample"),
        pl.lit(NETWORK_SHA).alias("sf16_network"),
        pl.lit(DEPTH).alias("sf16_depth"),
        pl.lit(MULTIPV).alias("sf16_multipv"),
    )
    frame.write_parquet(out)
    print(f"wrote {frame.height} re-scored rows to {out}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sample")
    p.add_argument("--month-file", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("run")
    p.add_argument("--sample", type=Path, required=True)
    p.add_argument("--engine", required=True)
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("apply")
    p.add_argument("--sample", type=Path, required=True)
    p.add_argument("--evals", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.cmd == "sample":
        _sample(args.month_file, args.out)
    elif args.cmd == "run":
        _run(args.sample, args.engine, args.out)
    else:
        _apply(args.sample, args.evals, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
