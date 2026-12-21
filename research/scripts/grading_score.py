"""Score all played turns after the opening. No fitting takes place here."""

from __future__ import annotations

import json
from pathlib import Path

import chess.engine
import numpy as np
import polars as pl
from fit_v3_gates import disagreement_check
from grading_calibration import BASE, SELECTION, adjust, metrics
from grading_calibration import PLAN as CALIBRATION
from grading_replay import records, sources, validate
from grading_search import PLAN, ROOT, november
from label_replay_v62 import checked, read
from rows_v6 import parse
from score_depth11 import classical_followup
from score_replay_v62 import clustered, digest
from validate_v5 import compare

from swindlefish.winprob.mistake import value

NOVEMBER = Path("docs/grading-november.json")


def rows(game, review, lines):
    raw = parse(game["pgn"])
    decisions = {r["ply"]: r for r in checked(game, review | {"candidates": lines})}
    for i, row in enumerate(review["rows"][1:], 1):
        white = row["white"]
        if (
            row["stm_rating"] != raw["white_elo" if white else "black_elo"]
            or row["opp_rating"] != raw["black_elo" if white else "white_elo"]
            or row["stm_legal_moves"] < 1
            or not 0 <= row["cost"] <= 1
            or row["in_check"] not in (0, 1)
        ):
            raise ValueError("Review inputs differ from the game")
        action = decisions.get(i)
        if bool(action) != bool(row.get("top")):
            raise ValueError("Missing or unexpected Maia prediction")
        extra = dict(gap=None, hit=None, three=None, engine_hit=None, covered=None)
        if action:
            uci = [m[0] for m in lines[i]]
            top = row["top"]
            if (
                not 0 <= row["risk"] <= 1
                or len(top) != min(3, len(uci))
                or len(set(top)) != len(top)
                or not set(top) <= set(uci)
            ):
                raise ValueError("Invalid Maia prediction")
            move = action["played"]
            extra = dict(
                gap=value(lines[i][0][1]) - value(lines[i][1][1]),
                hit=move == top[0],
                three=move in top,
                engine_hit=move == uci[0],
                covered=move in uci,
            )
        yield {
            **{k: v for k, v in row.items() if k not in ("top", "risk")},
            **extra,
            "site": game["id"],
            "window": game["window"],
            "tagged": game["tagged"],
            "n": game["plies"] - 1,
            "ply": i,
            "stm_clock": row["stm"],
            "opp_clock": row["opp"],
            "y": game["result"] if white else 1 - game["result"],
        }


def collect(games, folder, plan):
    validate(games, folder, plan)
    reviews = folder / "reviews"
    manifest = read(reviews / "manifest.json")
    if manifest != dict(files=sources(), search=digest(folder / "manifest.json")):
        raise ValueError("Changed app or searches")
    turns = []
    for game in games:
        lines, source = records(game, folder)
        record = read(reviews / (game["id"] + ".json"))
        if record["source"] != source:
            raise ValueError("Search changed after review")
        turns.extend(rows(game, record, lines))
    frame = pl.DataFrame(turns, infer_schema_length=None)
    if frame["site"].n_unique() != len(games) or len(frame) != sum(g["plies"] - 1 for g in games):
        raise ValueError("Missing games or turns")
    return frame


def bands(f):
    rating = f["stm_rating"]
    clock = f["stm"]
    move = f["ply"] // 2 + 1
    gap = f["gap"]
    return {
        "rating_under_1400": rating < 1400,
        "rating_1400_1799": (rating >= 1400) & (rating < 1800),
        "rating_1800_plus": rating >= 1800,
        "seconds_under_3": clock < 3,
        "seconds_3_to_10": (clock >= 3) & (clock < 10),
        "seconds_10_to_60": (clock >= 10) & (clock < 60),
        "seconds_60_plus": clock >= 60,
        "moves_1_10": move <= 10,
        "moves_11_30": (move > 10) & (move <= 30),
        "moves_31_plus": move > 30,
        "gap_under_5pp": gap < 0.05,
        "gap_5_to_15pp": (gap >= 0.05) & (gap < 0.15),
        "gap_15pp_plus": gap >= 0.15,
        "in_check": f["in_check"] == 1,
        "forced": f["stm_legal_moves"] == 1,
        "reviewed": f["own"],
        "opponent": ~f["own"],
        "tagged": f["tagged"],
        "untagged": ~f["tagged"],
    }


def diagnose(f):
    y, p, base = (f[k].to_numpy() for k in ["y", "played", "v2"])
    comparison = compare(f, y, base, p)
    ids = f["site"].to_numpy()
    result = dict(
        games=comparison["games"],
        turns=len(f),
        predicted=p.mean(),
        observed=y.mean(),
        bias_pp=100 * comparison["bias"],
        bias_interval_pp=clustered(ids, 100 * (p - y))["ci"],
        loss=comparison["candidate"],
        change=comparison["delta"],
        interval=comparison["ci"],
    )
    moves = f.drop_nulls("hit")
    if len(moves):
        delta = moves["hit"].to_numpy().astype(float) - moves["engine_hit"].to_numpy()
        result["moves"] = dict(
            decisions=len(moves),
            maia=moves["hit"].mean(),
            engine=moves["engine_hit"].mean(),
            top3=moves["three"].mean(),
            coverage=moves["covered"].mean(),
            lift=clustered(moves["site"].to_numpy(), delta),
        )
    return result


def sf16_reference(frame):
    # This reconstructs the SF16 curve from rounded cp, not the original internal evaluation.
    return np.array(
        [
            chess.engine.Cp(int(cp)).wdl(model="sf16", ply=int(ply)).expectation()
            for cp, ply in frame.select("cp", "ply").iter_rows()
        ]
    )


def summarize(frame):
    result = classical_followup(frame)
    result["sf16_diagnostic"] = disagreement_check(
        frame["site"].to_numpy(),
        frame["y"].to_numpy(),
        frame["played"].to_numpy(),
        sf16_reference(frame),
    )
    result["overall"] = diagnose(frame)
    result["segments"] = {
        name: diagnose(frame.filter(mask)) for name, mask in bands(frame).items() if mask.any()
    }
    result["windows"] = [
        diagnose(frame.filter(pl.col("window") == i)) for i in sorted(frame["window"].unique())
    ]
    return result


def promote(trials, selected):
    q = trials[selected]
    if q["interval"][1] < 0 and q["worst_pp"] <= trials[BASE]["worst_pp"]:
        return selected
    return BASE


def candidate(frame, selection):
    raw, y = frame["played"].to_numpy(), frame["y"].to_numpy()
    trials = {
        kind: metrics(frame, y, raw, adjust(frame, raw, kind, weights))
        for kind, weights in selection["params"].items()
    }
    return trials, promote(trials, selection["selected"])


def save(path, result):
    data = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if path.exists() and path.read_text() != data:
        raise ValueError(f"Refusing to replace different results in {path}")
    path.write_text(data)


def study():
    games = november()
    f = collect(games, ROOT / "november", PLAN)
    choice = read(SELECTION)
    if choice["protocol"] != digest(CALIBRATION) or choice["model"] != digest(
        Path("app/src/model/modelV61.json")
    ):
        raise ValueError("Selection has changed")
    if len(games) != 2000 or len(f) != 131212:
        raise ValueError("Incomplete November panel")
    trials, selected = candidate(f, choice)
    result = dict(
        protocol=digest(PLAN),
        selection=digest(SELECTION),
        reference=summarize(f),
        trials=trials,
        selected=selected,
    )
    save(NOVEMBER, result)
    print("December candidate", selected, flush=True)


if __name__ == "__main__":
    study()
