"""Fresh engine inputs for a broad, chronological training and evaluation sample."""

from __future__ import annotations

import argparse
import re
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import polars as pl
from sample_v6 import CAL, COUNT, ROOT, TEST, TRAIN, WINDOWS, key, read
from v5_rows import flag_turn

from swindlefish.data.extract import parse_headers
from swindlefish.data.games import parse_clock, parse_time_control
from swindlefish.engines.base import UCIEngine
from swindlefish.winprob.history import game_rows
from swindlefish.winprob.v5 import GEOMETRY, enrich, geometry

ENGINE = Path("data/v5/Stockfish-sf_16/src/stockfish")
GAMES_PER_TEST_WINDOW = 500
COMMENT = re.compile(r"\{([^}]*)\}")
NUMBER = re.compile(r"\d+\.+")
SCORE = re.compile(r" score (cp|mate) (-?\d+) ")
WIN = {"1-0": 1.0, "1/2-1/2": 0.5, "0-1": 0.0}


def parse(text):
    head, _, body = text.partition("\n\n")
    h = parse_headers(head)
    base, inc = parse_time_control(h["TimeControl"])
    clk = [t for c in COMMENT.findall(body) if (t := parse_clock(c)) is not None]
    tokens = NUMBER.sub(" ", COMMENT.sub(" ", body)).split()
    if not tokens or tokens[-1] != h["Result"] or len(clk) != len(tokens) - 1 or len(clk) < 2:
        return None
    return dict(
        site=h["Site"],
        white_elo=int(h["WhiteElo"]),
        black_elo=int(h["BlackElo"]),
        white_id=key(h["White"].lower()).hex()[:24],
        black_id=key(h["Black"].lower()).hex()[:24],
        white_title=h.get("WhiteTitle", ""),
        black_title=h.get("BlackTitle", ""),
        white_score=WIN[h["Result"]],
        clock=clk,
        moves=[san.rstrip("!?") for san in tokens[:-1]],
        base_seconds=base,
        starts=tuple(
            base / (2 if h.get(side + "Berserk") == "true" else 1) for side in ("White", "Black")
        ),
        increment=inc,
        termination=h["Termination"],
        tagged="[%eval" in body,
    )


def plies(site, n):
    # Rotate two opposing four-ply blocks around the game. Every played turn
    # after the first has the same inclusion probability within its game.
    if n <= 9:
        return list(range(1, n))
    start = int.from_bytes(key(site)[:8], "big") % (n - 1)
    return sorted(1 + (start + k + j) % (n - 1) for k in (0, (n - 1) // 2) for j in range(4))


class Search(UCIEngine):
    def __init__(self, hash_mb=1):
        super().__init__([str(ENGINE)], {"Threads": "1", "Hash": str(hash_mb)})
        if self.identity != "Stockfish 16":
            self.close()
            raise ValueError(f"Expected Stockfish 16, got {self.identity}")

    def evaluate(self, fen, depth):
        self.send(f"ucinewgame\nposition fen {fen}\ngo depth {depth}")
        last = None
        for line in self.read_until("bestmove"):
            if line.startswith(f"info depth {depth} ") and " score " in line:
                last = line
            elif line.startswith("bestmove"):
                if last and (m := SCORE.search(last)):
                    return m[1], int(m[2])
                raise ValueError((fen, last))
        raise RuntimeError("Stockfish stopped")


def replay(g, engine, depth, history, *, selected=None):
    n = len(g["moves"])
    played = plies(g["site"], n) if selected is None else selected
    turns = played + ([n] if flag_turn(g) else [])
    wanted = set(turns)
    needed = {i - lag for i in turns for lag in range(history + 1) if i > lag}
    legal = wanted | {i - 1 for i in turns}
    board = chess.Board()
    cp, mate, checks, counts, material = (
        [None] * n,
        [None] * n,
        [False] * (n + 1),
        [0] * (n + 1),
        [],
    )
    extra = []
    pairs = []
    for i in range(n + 1):
        for color in (chess.WHITE, chess.BLACK):
            own = board.occupied_co[color]
            material.extend(
                (own & pieces).bit_count()
                for pieces in (board.pawns, board.knights, board.bishops, board.rooks, board.queens)
            )
        if i in legal:
            counts[i] = board.legal_moves.count()
        if i in needed:
            fen = board.fen()
            if i == n and not counts[i]:
                raise ValueError("Terminal position cannot flag")
            kind, v = engine.evaluate(fen, depth)
            (cp if kind == "cp" else mate)[i - 1] = v if board.turn else -v
        if i in wanted:
            checks[i] = board.is_check()
            extra.append(
                dict(zip(GEOMETRY, geometry(board), strict=True))
                | {
                    "site": g["site"],
                    "fen": fen,
                    "tagged": g["tagged"],
                    "flagged": i == n,
                    "weight": 1.0 if i == n else (n - 1) / len(played),
                    "can_win": not board.has_insufficient_material(board.turn),
                    "can_lose": not board.has_insufficient_material(not board.turn),
                }
            )
        if i < n:
            m = board.push_san(g["moves"][i])
            if not m:
                raise ValueError("Null move")
            if i in wanted:
                extra[-1]["played"] = m.uci()
        elif i in wanted:
            extra[-1]["played"] = ""
    data = game_rows(
        {
            **g,
            "eval_cp": cp,
            "mate_in": mate,
            "material": material,
            "legal_moves": counts,
            "in_check": checks,
        },
        turns,
    )
    for j, row in enumerate(extra):
        row.update({k: v[j] for k, v in data.items()})
        pairs.append(row)
    return pairs


def process(task):
    month, index, depth, limit, history, *mode = task
    classical = mode == ["classical"]
    folder = f"d{depth}-k{history}-n{limit}" + ("-classical" if classical else "")
    path = ROOT / folder / f"{month}-{index}.parquet"
    path.parent.mkdir(exist_ok=True)
    roster = path.with_suffix(".games.parquet")
    if path.exists() and roster.exists():
        return
    rows = []
    games = []
    start = time.monotonic()
    raw = read(ROOT / "windows" / f"{month}-{index}.zst")
    with Search(16 if depth >= 10 else 1) as engine:
        if classical:
            engine.send("setoption name Use NNUE value false")
        for text in raw:
            g = parse(text)
            if g is None:
                continue
            rows.extend(replay(g, engine, depth, history))
            games.append(
                {
                    k: v
                    for k, v in g.items()
                    if k not in ("moves", "white_title", "black_title", "starts")
                }
                | {"flagged": flag_turn(g)}
            )
            if len(games) == limit:
                break
    if len(games) != limit:
        raise ValueError("Short window")
    frame = enrich(pl.DataFrame(rows, infer_schema_length=None))
    if history < 10:
        frame = frame.drop(
            "ev_std10", "ev_max10", "ev_min10", "ev_max_drop10", "ev_lag4", "ev_lag8"
        )
    for dest, table in [(roster, pl.DataFrame(games, infer_schema_length=None)), (path, frame)]:
        temp = dest.with_name(dest.name + ".partial")
        table.write_parquet(temp)
        temp.replace(dest)
    print(path, len(games), len(rows), f"{time.monotonic() - start:.1f}s", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["train", "test", "deep", "classical", "pilot"])
    parser.add_argument("--workers", type=int, default=6)
    a = parser.parse_args()
    if a.mode == "train":
        jobs = [(month, i, 6, COUNT, 2) for month in [*TRAIN, CAL] for i in range(WINDOWS)]
    elif a.mode == "test":
        jobs = [(TEST, i, 6, GAMES_PER_TEST_WINDOW, 10) for i in range(WINDOWS)]
    elif a.mode == "classical":
        jobs = [(TEST, i, 12, 100, 10, "classical") for i in range(WINDOWS)]
    elif a.mode == "deep":
        jobs = [(TEST, i, 12, 100, 10) for i in range(WINDOWS)]
    else:
        jobs = [(TRAIN[0], 0, 6, 200, 2)]
    with ProcessPoolExecutor(max_workers=a.workers) as pool:
        list(pool.map(process, jobs))
