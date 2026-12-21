"""Curve v4: score collected chess.com games with Stockfish 16 at every ply.

chess.com PGNs carry clocks but no evals. This parses each game into a
`GameRecord` (`swindlefish.data.games`), searches the position after every move at
depth 12, MultiPV 1, and writes the evals White-POV, exactly as Lichess annotates,
so `build_history_rows.py` reads the output unchanged.

MultiPV 1 instead of the app's 20: on 150 Lichess positions the two agree with
slope 0.992 and a 10cp median difference, at 17ms against 267ms a position.

chess.com terminations are mapped onto the Lichess filter: "won on time" is
`Time forfeit`, abandonment and timeout against insufficient material are dropped,
everything else (checkmate, resignation, agreed and rules draws) is `Normal`.

Usage (from the repo root):
    uv run python research/scripts/score_chesscom.py --games data/chesscom/games.jsonl \
        --engine /path/to/stockfish16 --out-dir data/chesscom/scored --shards 6
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import chess.engine
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_games import SCHEMA, to_row  # noqa: E402

from swindlefish.data.games import extract_game  # noqa: E402

DEPTH = 12
MULTIPV = 1
HASH_MB = 16
EXPECTED_ENGINE = "Stockfish 16"

_TERMINATION_RE = re.compile(r'^\[Termination "([^"]*)"\]', re.MULTILINE)


def lichess_termination(text: str) -> str | None:
    """The Lichess termination a chess.com one corresponds to, or None to drop it."""
    lowered = text.lower()
    if "abandon" in lowered or "timeout vs insufficient" in lowered:
        return None
    if "on time" in lowered:
        return "Time forfeit"
    return "Normal"


def normalise_pgn(pgn: str) -> str | None:
    match = _TERMINATION_RE.search(pgn)
    if match is None:
        return None
    mapped = lichess_termination(match.group(1))
    if mapped is None:
        return None
    return pgn[: match.start(1)] + mapped + pgn[match.end(1) :]


def white_pov(score: chess.engine.PovScore) -> tuple[int | None, int | None]:
    white = score.white()
    mate = white.mate()
    if mate is not None:
        return None, mate
    return white.score(), None


def analyse_position(engine: chess.engine.SimpleEngine, board: chess.Board):
    """A fresh search of the FEN without moves from this or earlier games."""
    lines = engine.analyse(
        board.copy(stack=False), chess.engine.Limit(depth=DEPTH), multipv=MULTIPV, game=object()
    )
    return white_pov(lines[0]["score"])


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
        cp, mate = analyse_position(engine, board)
        evals.append(cp)
        mates.append(mate)
    return evals, mates


def score_shard(lines: list[str], engine_path: str, out: str, month: str) -> dict:
    started = time.monotonic()
    engine = chess.engine.SimpleEngine.popen_uci(engine_path)
    name = engine.id.get("name", "")
    if name != EXPECTED_ENGINE:
        engine.quit()
        raise SystemExit(f"expected {EXPECTED_ENGINE}, got {name!r}")
    engine.configure({"Hash": HASH_MB, "Threads": 1, "Use NNUE": False})
    rows, dropped, positions = [], 0, 0
    for line in lines:
        item = json.loads(line)
        pgn = normalise_pgn(item["pgn"])
        record = extract_game(pgn, require_eval=False) if pgn else None
        if record is None:
            dropped += 1
            continue
        try:
            row = _score_record(engine, record, month, item["time_class"])
        except (ValueError, chess.engine.EngineError) as error:
            # One bad game must not sink its shard: count it and move on.
            print(f"dropped {item['url']}: {error}", file=sys.stderr)
            dropped += 1
            continue
        positions += sum(1 for v in row["eval_cp"] if v is not None)
        rows.append(row)
    engine.quit()
    schema = {**SCHEMA, "time_class": pl.String}
    frame = pl.DataFrame(rows, schema=schema)
    frame.write_parquet(out, compression="zstd")
    return {
        "out": out,
        "games": frame.height,
        "dropped": dropped,
        "positions": positions,
        "engine": name,
        "search": "classical-fresh-fen-d12",
        "seconds": round(time.monotonic() - started, 1),
    }


def _score_record(engine, record, month: str, time_class: str) -> dict:
    """Search every post-move position of one game; returns its games_v4 row."""
    record.eval_cp, record.mate_in = rescore_moves(engine, record.moves)
    row = to_row(record, month, 0.0)
    row["time_class"] = time_class
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--games", type=Path, required=True)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--shards", type=int, default=6)
    parser.add_argument("--month", choices=["chesscom"], default="chesscom")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    lines = args.games.read_text().splitlines()[: args.limit]
    args.out_dir.mkdir(parents=True, exist_ok=True)
    shards = [lines[i :: args.shards] for i in range(args.shards)]
    with ProcessPoolExecutor(max_workers=args.shards) as pool:
        futures = [
            pool.submit(
                score_shard,
                shard,
                args.engine,
                str(args.out_dir / f"shard{i}.parquet"),
                args.month,
            )
            for i, shard in enumerate(shards)
        ]
        stats = [f.result() for f in futures]
    (args.out_dir / "score.json").write_text(json.dumps(stats, indent=1))
    print(json.dumps(stats, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
