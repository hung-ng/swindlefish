"""Check the fast archive reader against python-chess on every sampling window."""

from __future__ import annotations

import io
import json
from dataclasses import asdict
from itertools import islice

import chess
import chess.pgn
import numpy as np
from rows_v6 import parse, replay
from sample_v6 import CAL, ROOT, TEST, TRAIN, WINDOWS, read

from swindlefish.data.games import extract_game
from swindlefish.winprob.history import FEATURE_NAMES, game_rows


class FixedSearch:
    """Deterministic scores isolate the replay logic from search variability."""

    def evaluate(self, fen, depth):
        return "cp", 10 if chess.Board(fen).turn else -10


def audit(raw):
    g = parse(raw)
    record = asdict(extract_game(raw, require_eval=False))
    for name in (
        "site",
        "base_seconds",
        "increment",
        "white_score",
        "white_elo",
        "black_elo",
        "clock",
        "termination",
    ):
        if g[name] != record[name]:
            raise ValueError(name)
    board = chess.Board()
    for san, uci in zip(g["moves"], record["moves"], strict=True):
        if board.push_san(san).uci() != uci:
            raise ValueError("Different move")
    headers = chess.pgn.read_headers(io.StringIO(raw))
    record["starts"] = [
        record["base_seconds"] / (2 if headers.get(tag) == "true" else 1)
        for tag in ("WhiteBerserk", "BlackBerserk")
    ]
    record.update(eval_cp=[10] * len(g["moves"]), mate_in=[None] * len(g["moves"]))
    rows = [r for r in replay(g, FixedSearch(), 6, 10) if not r["flagged"]]
    want = game_rows(record, [r["ply_index"] for r in rows])
    for name in (*FEATURE_NAMES, "result"):
        np.testing.assert_allclose(
            [r[name] for r in rows], want[name], equal_nan=True, err_msg=name
        )
    return len(g["moves"]), len(rows)


def main():
    total = dict(games=0, tagged=0, plies=0, positions=0)
    for month in [*TRAIN, CAL, TEST]:
        for i in range(WINDOWS):
            games = read(ROOT / "windows" / f"{month}-{i}.zst")
            for tagged in (True, False):
                sample = (x for x in games if ("[%eval" in x) == tagged and parse(x))
                for raw in islice(sample, 3):
                    plies, n = audit(raw)
                    total["games"] += 1
                    total["tagged"] += tagged
                    total["plies"] += plies
                    total["positions"] += n
    if total["games"] != 6 * WINDOWS * (len(TRAIN) + 2):
        raise ValueError("Missing audit sample")
    (ROOT / "audit.json").write_text(json.dumps(total, indent=2) + "\n")
    print(total)


if __name__ == "__main__":
    main()
