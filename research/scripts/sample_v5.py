"""Sample games before checking for engine annotations, then rescore with fresh searches."""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

import chess
import chess.engine
import polars as pl
from extract_games import MONTH_SOURCE_TEMPLATE
from score_chesscom import white_pov

from swindlefish.data.extract import parse_headers
from swindlefish.data.games import extract_game
from swindlefish.data.windows import open_windows

ROOT = Path("data/v5")


def group_id(key: str) -> str:
    return hashlib.sha256(("sf5:" + key.lower()).encode()).hexdigest()[:24]


def collect(month: str, n: int, phase: float, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    config = out / f"{month}.sample.json"
    expected = {"phase": phase, "count": n, "windows": 8}
    if config.exists() and json.loads(config.read_text()) != expected:
        raise ValueError("Use a separate source directory for another sample")
    if not config.exists():
        if list(out.glob(f"{month}-*.jsonl")):
            raise ValueError("Existing sample has no phase metadata")
        config.write_text(json.dumps(expected))
    if all((out / f"{month}-{i}.jsonl").exists() for i in range(8)):
        return
    for window in open_windows(
        MONTH_SOURCE_TEMPLATE.format(month=month), n_windows=8, workers=2, phase=phase
    ):
        path = out / f"{month}-{window.index}.jsonl"
        if path.exists():
            continue
        selected = 0
        tmp = path.with_suffix(".partial")
        with tmp.open("w") as f:
            for game in sorted(
                window.games,
                key=lambda s: group_id(parse_headers(s.partition("\n\n")[0]).get("Site", "")),
            ):
                record = extract_game(game, require_eval=False)
                if not record:
                    continue
                headers = parse_headers(game)
                item = asdict(record)
                item.update(
                    month=month,
                    tagged="[%eval" in game,
                    white_id=group_id(headers["White"]),
                    black_id=group_id(headers["Black"]),
                )
                # Never seed a search or a history feature from optional server analysis.
                item["eval_cp"] = [None] * record.plies
                item["mate_in"] = [None] * record.plies
                f.write(json.dumps(item) + "\n")
                selected += 1
                if selected == n:
                    break
        if selected != n:
            raise ValueError(f"Only {selected} eligible games")
        tmp.replace(path)
        print(path, selected, flush=True)


def score_batch(task: tuple[list, argparse.Namespace]) -> list:
    rows, args = task
    with chess.engine.SimpleEngine.popen_uci(args.engine) as engine:
        if not engine.id["name"].startswith("Stockfish 16"):
            raise ValueError(engine.id)
        engine.configure({"Threads": 1, "Hash": args.hash_mb})
        return [score(item, engine, args.depth, args.review) for item in rows]


def score(item: dict, engine: chess.engine.SimpleEngine, depth: int, review: str) -> dict:
    board = chess.Board()
    evaluations = []
    mates = []
    for uci in item["moves"]:
        board.push_uci(uci)
        if board.is_checkmate():
            cp, mate = None, -1 if board.turn else 1
        elif board.is_game_over():
            cp, mate = 0, None
        else:
            lines = 20 if review == ("white" if board.turn else "black") else 1
            best = engine.analyse(
                board.copy(stack=False),
                chess.engine.Limit(depth=depth),
                game=object(),
                multipv=lines,
                info=chess.engine.INFO_SCORE,
            )
            cp, mate = white_pov(best[0]["score"])
        evaluations.append(cp)
        mates.append(mate)
    return {**item, "eval_cp": evaluations, "mate_in": mates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["collect", "score"])
    parser.add_argument("months", nargs="+")
    parser.add_argument("--per-window", type=int, default=200)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--phase", type=float, default=0.413)
    parser.add_argument("--depth", type=int, default=8)
    parser.add_argument("--engine", default="data/v5/Stockfish-sf_16/src/stockfish")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--review", choices=["white", "black", "single"], default="single")
    parser.add_argument("--hash-mb", type=int, default=2)
    parser.add_argument("--source", type=Path, default=ROOT / "raw")
    args = parser.parse_args()
    if min(args.per_window, args.workers, args.depth, args.hash_mb) < 1 or args.offset < 0:
        parser.error("Invalid sample or engine settings")
    if args.mode == "collect":
        for month in args.months:
            collect(month, args.per_window, args.phase, args.source)
        return
    dest = ROOT / f"d{args.depth}-{args.review}-h{args.hash_mb}-n{args.per_window}"
    if args.offset:
        dest = dest.with_name(dest.name + f"-o{args.offset}")
    dest.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for month in args.months:
            files = sorted(args.source.glob(month + "-*.jsonl"))
            if len(files) != 8:
                raise ValueError(f"Expected eight input windows for {month}")
            for path in files:
                out = dest / path.with_suffix(".parquet").name
                rows = [
                    json.loads(line)
                    for line in path.read_text().splitlines()[
                        args.offset : args.offset + args.per_window
                    ]
                ]
                # Recovered Chess.com ratings can leave short shards.
                if not rows or (month != "fresh" and len(rows) != args.per_window):
                    raise ValueError(f"Insufficient rows in {path}")
                if out.exists():
                    if pl.read_parquet(out, columns=["site"])["site"].to_list() != [
                        g["site"] for g in rows
                    ]:
                        raise ValueError(f"Sample mismatch at {out}")
                    continue
                chunks = pool.map(
                    score_batch, ((rows[i : i + 15], args) for i in range(0, len(rows), 15))
                )
                results = [g for chunk in chunks for g in chunk]
                frame = pl.DataFrame(results, infer_schema_length=None)
                tmp = out.with_suffix(".partial")
                frame.write_parquet(tmp)
                tmp.replace(out)
                print(out, len(frame), sum(len(g["moves"]) for g in results), flush=True)


if __name__ == "__main__":
    main()
