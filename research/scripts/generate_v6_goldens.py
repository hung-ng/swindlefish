"""Check both browser models with the same anonymized PGNs as v5."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict

import chess
import polars as pl
from fit_mistake import OUTPUT
from fit_v6 import OUT
from mistake_rows import candidates
from rows_v6 import Search
from scipy.special import expit

from swindlefish.data.games import extract_game
from swindlefish.winprob.history import game_rows
from swindlefish.winprob.mistake import features, summary
from swindlefish.winprob.v5 import GEOMETRY, enrich, evaluate, geometry
from swindlefish.winprob.v6 import forecasts, probability


def checks(case, model, risk, engine, predict=forecasts):
    game = asdict(extract_game(case["pgn"]))
    picks = [r["ply_index"] for r in case["checks"]]
    board = chess.Board()
    extra = []
    for i, uci in enumerate(game["moves"], 1):
        board.push_uci(uci)
        if i in picks:
            extra.append(
                dict(zip(GEOMETRY, geometry(board), strict=True))
                | dict(
                    fen=board.fen(),
                    can_win=not board.has_insufficient_material(board.turn),
                    can_lose=not board.has_insufficient_material(not board.turn),
                )
            )
    frame = enrich(pl.DataFrame(game_rows(game, picks)).hstack(pl.DataFrame(extra)))
    scores, draws, flags, live = predict(model, frame, case["site"])
    out = []
    for i, row in enumerate(frame.iter_rows(named=True)):
        flag = flags[i]
        check = dict(
            ply=picks[i],
            score=scores[i],
            live=live[i],
            flag=flag,
            draw=draws[i] * (1 - flag) + flag * (not row["can_lose"]),
        )
        if engine is not None and row["stm_legal_moves"] > 1:
            moves = candidates(engine, row["fen"], 7)
            pos, choices = features(row["fen"], moves, row)
            probs = expit(evaluate(risk["policy"], pl.DataFrame(choices)))
            pos.update(summary([c["loss"] for c in choices], probs.tolist()))
            q = probability(evaluate(risk["risk"], pl.DataFrame([pos])), risk["calibration"])[0]
            check.update(risk=q, moves=[dict(uci=m, evalCp=v) for m, v in moves])
        out.append(check)
    return out


def main():
    cases = json.loads(OUT.with_name("goldensV5.json").read_text())
    p = argparse.ArgumentParser(description=__doc__)
    variant = p.add_mutually_exclusive_group()
    variant.add_argument("--v61", action="store_true")
    variant.add_argument("--nnue", action="store_true")
    args = p.parse_args()
    if args.v61:
        from swindlefish.winprob.v61 import forecasts as predict

        model = json.loads(OUT.with_name("modelV61.json").read_text())
        data = [checks(case, model, None, None, predict) for case in cases]
        dest = OUT.with_name("goldensV61.json")
    else:
        model = json.loads(OUT.read_text())
        source = OUTPUT.with_name("modelMistakeNNUE.json") if args.nnue else OUTPUT
        risk = json.loads(source.read_text())
        with Search() as engine:
            engine.send(
                f"setoption name Use NNUE value {str(args.nnue).lower()}\n"
                "setoption name MultiPV value 20"
            )
            data = [checks(case, model, risk, engine) for case in cases]
        if args.nnue:
            data = [
                [{k: r[k] for k in ("ply", "moves", "risk")} for r in game if "risk" in r]
                for game in data
            ]
        dest = OUT.with_name("goldensV6NNUE.json" if args.nnue else "goldensV6.json")
    dest.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n")
    print(len(cases), sum(map(len, data)), sum("risk" in c for game in data for c in game))


if __name__ == "__main__":
    main()
