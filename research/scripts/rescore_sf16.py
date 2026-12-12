"""Re-score off-corpus positions with the app's engine for Plan 001 v3.2 G8 and G9.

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

`run` is resumable: keys already in its output file are skipped.
"""

from __future__ import annotations

import argparse
import glob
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


def _run(sample: Path, engine_path: str, out: Path) -> None:
    rows = pl.read_parquet(sample, columns=["key", "fen"]).rows()
    shard = os.environ.get("SHARD")
    if shard:
        i, n = (int(x) for x in shard.split("/"))
        rows = rows[i::n]
    done = set()
    if out.exists():
        done = {json.loads(line)["key"] for line in out.read_text().splitlines() if line}
    engine = chess.engine.SimpleEngine.popen_uci([engine_path])
    name = engine.id.get("name", "")
    if not name.startswith(EXPECTED_ENGINE):
        engine.quit()
        raise SystemExit(f"engine reports {name!r}, expected {EXPECTED_ENGINE}")
    engine.configure({"Threads": 1, "Hash": HASH_MB})
    with out.open("a") as fh:
        for key, fen in rows:
            if key in done:
                continue
            engine.protocol.send_line("ucinewgame")
            info = engine.analyse(
                chess.Board(fen), chess.engine.Limit(depth=DEPTH), multipv=MULTIPV
            )
            eval_cp, is_mate = score_to_row(info[0]["score"].relative)
            fh.write(json.dumps({"key": key, "eval_cp": eval_cp, "is_mate": is_mate,
                                 "depth": info[0].get("depth")}) + "\n")  # fmt: skip
            fh.flush()
    engine.quit()


def _apply(sample: Path, evals_glob: str, out: Path) -> None:
    evals = {}
    for path in sorted(glob.glob(evals_glob)):
        for line in Path(path).read_text().splitlines():
            if line:
                e = json.loads(line)
                evals[e["key"]] = (e["eval_cp"], e["is_mate"])
    frame = apply_rescore(pl.read_parquet(sample), evals)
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
