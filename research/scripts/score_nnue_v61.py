"""Check each browser search against native Stockfish and score matched games."""

from __future__ import annotations

import hashlib
import json
import math

import chess
import numpy as np
import polars as pl
from browser_nnue_v61 import ASSETS, DIGEST, NET, arguments, jobs, select, source
from fit_v6 import OUT
from mistake_rows import LINE, scalar
from rows_v6 import ENGINE, Search
from validate_v5 import compare

from swindlefish.winprob.history import EVAL_CLAMP_CP
from swindlefish.winprob.v6 import forecasts

SETTINGS = {"classical": 12, "nnue": 12, "fast": 11}


def native_searches(rows):
    """Check every rank, move, score type and score, including mate distance."""
    for mode, depth in SETTINGS.items():
        with Search(16) as engine:
            engine.send("setoption name Use NNUE value " + str(mode != "classical").lower())
            for i, row in enumerate(rows):
                lines = row["lines"]
                fen = row["fen"]
                engine.send(
                    f"setoption name MultiPV value {lines}\nucinewgame\n"
                    f"position fen {fen}\ngo depth {depth}"
                )
                scores = {}
                for line in engine.read_until("bestmove"):
                    if line.startswith("bestmove"):
                        break
                    if line.startswith(f"info depth {depth} ") and (m := LINE.search(line)):
                        scores[int(m[1])] = [m[4], m[2], int(m[3])]
                wanted = min(lines, chess.Board(fen).legal_moves.count())
                actual = row[mode]["moves"]
                if (
                    len(scores) != wanted
                    or len(actual) != wanted
                    or len({m[0] for m in actual}) != wanted
                ):
                    raise ValueError(f"Incomplete search {i}, {mode}")
                if actual != [scores[k] for k in range(1, wanted + 1)]:
                    raise ValueError(f"Browser and native disagree on search {i}, {mode}")
        print(mode, len(rows), "matched", flush=True)


def override(frame, rows, mode):
    """Use the best score in a candidate search, with the previous evaluations held fixed."""
    values = []
    for row in rows:
        _, kind, score = max(row[mode]["moves"], key=lambda m: scalar(m[1], m[2]))
        mate = kind == "mate"
        cp = scalar(kind, score)
        values.append(
            dict(
                ev_cp=float(np.clip(cp, -EVAL_CLAMP_CP, EVAL_CLAMP_CP)),
                eval_scalar=cp,
                mate_sign=float(np.sign(score)) if mate else 0.0,
                is_mate=int(mate),
                mate_moves=float(abs(score)) if mate else math.nan,
            )
        )
    return frame.with_columns(pl.DataFrame(values).get_columns())


def contrast(frame, p, q):
    delta = np.abs(p - q)
    return compare(frame, frame["result"].to_numpy(), p, q) | dict(
        mean_abs_change=delta.mean(),
        median_abs_change=np.median(delta),
        over_5pp=int((delta > 0.05).sum()),
    )


def predictions(model, f):
    return forecasts(model, f)[0]


def compare_searches(model, classical, nnue, rows):
    if any(row["fen"] != fen for row, fen in zip(rows, classical["fen"], strict=True)):
        raise ValueError("Different search order")
    scores = {}
    times = {}
    for mode in SETTINGS:
        history = classical if mode == "classical" else nnue
        updated = override(history, rows, mode)
        if rows[0]["lines"] == 1 and mode != "fast":
            for name in ("ev_cp", "is_mate", "mate_sign", "mate_moves"):
                np.testing.assert_allclose(history[name], updated[name], equal_nan=True)
        scores[mode] = predictions(model, updated)
        ms = np.array([r[mode]["ms"] for r in rows])
        times[mode] = dict(
            mean=ms.mean(), p50=np.median(ms), p90=np.quantile(ms, 0.9), total=ms.sum()
        )
    return dict(
        positions=len(rows),
        milliseconds=times,
        top_match=sum(r["nnue"]["moves"][0][0] == r["classical"]["moves"][0][0] for r in rows),
        classical_to_nnue=contrast(classical, scores["classical"], scores["nnue"]),
        nnue_to_fast=contrast(classical, scores["nnue"], scores["fast"]),
    )


def main():
    args = arguments()
    classical, nnue = source(args)
    header, *rows = [
        json.loads(line) for line in (args.out / "search.jsonl").read_text().splitlines()
    ]
    for i, (job, row) in enumerate(zip(jobs(args, classical), rows, strict=True)):
        if row["index"] != i or row["fen"] != job["fen"] or row["lines"] != job["lines"]:
            raise ValueError("Search manifest mismatch")
    if not all(
        hashlib.sha256((p / NET).read_bytes()).hexdigest() == DIGEST
        for p in (ASSETS, ENGINE.parent)
    ):
        raise ValueError("Network mismatch")
    native_searches(rows)
    model = json.loads(OUT.read_text())
    out = header | dict(
        version=json.loads((ASSETS.parent / "package.json").read_text())["version"],
        network_bytes=(ASSETS / NET).stat().st_size,
        network_sha256=DIGEST,
        model_sha256=hashlib.sha256(OUT.read_bytes()).hexdigest(),
        matched_searches=len(rows) * len(SETTINGS),
        exact_move_scores=sum(len(r[mode]["moves"]) for r in rows for mode in SETTINGS),
    )
    for name, n, pack in [
        ("single", args.count, rows[: args.count]),
        ("multi", args.multi, rows[args.count :]),
    ]:
        out[name] = compare_searches(model, select(classical, n), select(nnue, n), pack)
    a, b = [f.filter(~pl.col("flagged")) for f in (classical, nnue)]
    out["native_all"] = contrast(a, predictions(model, a), predictions(model, b))
    dest = args.out / "browser-results.json"
    dest.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    print(dest)


if __name__ == "__main__":
    main()
