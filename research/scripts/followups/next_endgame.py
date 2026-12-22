"""Find the first played decision where a player can keep or give up a forced win."""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from pathlib import Path

import chess
import chess.gaviota
import chess.syzygy
import polars as pl
from next_endgame_fetch import ROOT as TABLES
from rows_v6 import ENGINE, Search, parse, replay
from sample_v6 import ROOT as V6
from sample_v6 import WINDOWS, read
from sample_v61 import ROOT as V61

ROOT = TABLES.parent
TRAIN = tuple(f"2026-{m:02}" for m in range(1, 9))
TEST = ("2026-09", "2026-10", "2026-11")


def windows():
    for month in (*TRAIN, *TEST):
        for folder in (V6, V61):
            if (folder == V6 and month == TEST[-1]) or (folder == V61 and month in TEST[:2]):
                continue
            for index in range(WINDOWS):
                yield month, folder / "windows" / f"{month}-{index}.zst"


def choices(board, tables):
    """Count theoretical results, ignoring repetitions and the fifty-move counter."""
    if board.castling_rights:
        return None
    parent = tables.probe_wdl(board)
    if parent <= 0:
        return None
    outcomes = {}
    for move in board.legal_moves:
        board.push(move)
        try:
            outcomes[move] = -tables.probe_wdl(board)
        finally:
            board.pop()
    wins = sum(value > 0 for value in outcomes.values())
    if not wins:
        raise ValueError("No winning child in a won position")
    if wins == len(outcomes):
        return None
    return {
        "wins": wins,
        "draws": sum(value == 0 for value in outcomes.values()),
        "losses": sum(value < 0 for value in outcomes.values()),
        "cursed": abs(parent) == 1 or any(abs(v) == 1 for v in outcomes.values()),
    }, outcomes


def decisions(moves, tables, distances):
    """Select each cohort before reading the played move. A turn can qualify for both."""
    board = chess.Board()
    selected = {}
    for ply, san in enumerate(moves):
        pieces = board.occupied.bit_count()
        if pieces <= (4 if selected else 5) and (probe := choices(board, tables)):
            counts, outcomes = probe
            dtm = distances.probe_dtm(board) if pieces <= 4 else None
            if dtm is not None and (dtm <= 0 or dtm % 2 == 0):
                raise ValueError("Gaviota and Syzygy disagree on a forced win")
            selected[ply] = dict(
                counts,
                first=not selected,
                pieces=pieces,
                dtm=dtm,
                material=chess.syzygy.calc_key(board),
                halfmoves=board.halfmove_clock,
                after=outcomes[board.parse_san(san)],
            )
            if pieces <= 4:
                break
        if not board.push_san(san):
            raise ValueError("Unexpected null move")
    return selected


def extract(path, tables, distances, engine):
    rows = []
    stats = Counter()
    for text in read(path):
        stats["games"] += 1
        # A standard game needs at least 27 captures to reach five pieces.
        if text.partition("\n\n")[2].count("x") < 27:
            continue
        game = parse(text)
        if game is None:
            stats["parse_skips"] += 1
            continue
        stats["replayed"] += 1
        selected = decisions(game["moves"], tables, distances)
        if not selected:
            continue
        # Exclude the unplayed final turn that rows_v6 otherwise adds on flag falls.
        played = replay(game | {"termination": "Normal"}, engine, 6, 10, selected=list(selected))
        for row in played:
            info = selected[row["ply_index"]]
            if row["stm_legal_moves"] != info["wins"] + info["draws"] + info["losses"]:
                raise ValueError("Legal move count changed in replay")
            rows.append(row | info | {"time_forfeit": game["termination"] == "Time forfeit"})
    return stats, pl.DataFrame(rows, infer_schema_length=None)


def cache_path(path):
    return ROOT / f"{path.parents[1].name}-{path.stem}.parquet"


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def main():
    started = time.monotonic()
    engine_hash = sha(ENGINE)
    with (
        chess.syzygy.open_tablebase(TABLES, load_dtz=False) as tables,
        chess.gaviota.open_tablebase(str(TABLES)) as distances,
        Search(1) as engine,
    ):
        engine.send("setoption name Use NNUE value false")
        for i, (_, path) in enumerate(windows(), 1):
            out = cache_path(path)
            meta = out.with_suffix(".json")
            inputs = dict(archive=sha(path), engine=engine_hash, extraction=sha(Path(__file__)))
            if (
                out.is_file()
                and meta.is_file()
                and json.loads(meta.read_text())["inputs"] == inputs
            ):
                continue
            stats, frame = extract(path, tables, distances, engine)
            frame.write_parquet(out)
            meta.write_text(json.dumps(dict(inputs=inputs, stats=stats, rows=sha(out))))
            print(i, path.name, len(frame), round(time.monotonic() - started, 1), flush=True)


if __name__ == "__main__":
    main()
