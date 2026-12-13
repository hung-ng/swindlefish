"""Curve v4: re-score whole Lichess games with the app's engine settings.

The app reviews a game with its own Stockfish 16 at depth 12 and reads Lichess's
`%eval` only until that search lands. The curves were fitted on Lichess's evals,
which come from deeper server searches. This re-searches every post-move position
of a sample of `extract_games.py` games at depth 12, MultiPV 1, and writes the same
schema with `eval_cp` and `mate_in` replaced and `+d12` appended to `month` (which
`fit_v4.py` reads as the eval-source flag), so `build_history_rows.py` reads
the output unchanged and samples the same plies as from the original games.

Games are chosen by a hash of their site, so a rerun picks the same ones.

Usage (from the repo root):
    uv run python research/scripts/rescore_games.py \
        --games 'data/games_v4/*_p0625.parquet' --per-file 450 \
        --engine /path/to/stockfish16 --out-dir data/games_v4_d12/test --shards 6
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import chess.engine
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fit_v4 import D12_SUFFIX  # noqa: E402
from score_chesscom import DEPTH, EXPECTED_ENGINE, HASH_MB, MULTIPV, white_pov  # noqa: E402


def _share(site: str) -> float:
    return int(hashlib.sha256(f"rescore:{site}".encode()).hexdigest()[:8], 16) / 2**32


def rescore_moves(engine: chess.engine.SimpleEngine, moves: list[str]) -> tuple[list, list]:
    """White-POV eval and mate after every move, as Lichess annotates them."""
    board = chess.Board()
    evals: list[int | None] = []
    mates: list[int | None] = []
    for uci in moves:
        board.push_uci(uci)
        if board.is_checkmate():
            evals.append(None)
            mates.append(-1 if board.turn == chess.WHITE else 1)
            continue
        if board.is_game_over():
            evals.append(0)
            mates.append(None)
            continue
        info = engine.analyse(board, chess.engine.Limit(depth=DEPTH), multipv=MULTIPV)
        top = info[0] if isinstance(info, list) else info
        cp, mate = white_pov(top["score"])
        evals.append(cp)
        mates.append(mate)
    return evals, mates


def rescore_shard(frame: pl.DataFrame, engine_path: str, out: str) -> dict:
    started = time.monotonic()
    engine = chess.engine.SimpleEngine.popen_uci(engine_path)
    name = engine.id.get("name", "")
    if not name.startswith(EXPECTED_ENGINE):
        engine.quit()
        raise SystemExit(f"expected {EXPECTED_ENGINE}, got {name!r}")
    engine.configure({"Hash": HASH_MB, "Threads": 1})
    evals, mates = [], []
    for moves in frame["moves"].to_list():
        e, m = rescore_moves(engine, moves)
        evals.append(e)
        mates.append(m)
    engine.quit()
    rescored = frame.with_columns(
        pl.Series("eval_cp", evals, dtype=frame.schema["eval_cp"]),
        pl.Series("mate_in", mates, dtype=frame.schema["mate_in"]),
        pl.col("month") + D12_SUFFIX,
    )
    rescored.write_parquet(out, compression="zstd")
    return {
        "out": out,
        "games": rescored.height,
        "engine": name,
        "seconds": round(time.monotonic() - started, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--games", required=True, help="space-separated globs")
    parser.add_argument("--per-file", type=int, required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--shards", type=int, default=6)
    args = parser.parse_args()
    paths = sorted(p for part in args.games.split() for p in glob.glob(part))
    picked = []
    for path in paths:
        frame = pl.read_parquet(path)
        order = frame.with_columns(
            pl.Series("_share", [_share(s) for s in frame["site"].to_list()])
        ).sort("_share")
        picked.append(order.head(args.per_file).drop("_share"))
    games = pl.concat(picked)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    shards = [games[i :: args.shards] for i in range(args.shards)]
    with ProcessPoolExecutor(max_workers=args.shards) as pool:
        futures = [
            pool.submit(rescore_shard, shard, args.engine, str(args.out_dir / f"shard{i}.parquet"))
            for i, shard in enumerate(shards)
        ]
        stats = [f.result() for f in futures]
    (args.out_dir / "rescore.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
