"""Test the probability of choosing any of the engine's costly candidates."""

import chess
import numpy as np
from grading_replay import records, validate
from grading_search import PLAN, november
from next_policy import by_game, interval
from next_policy_clock import matrix
from next_policy_data import NOV, identity
from next_policy_models import read_rows
from next_policy_verify import verify_inputs
from next_score import save

from swindlefish.winprob.mistake import value

NAMES = ("maia", "maia3", "both")


def labels(row, lines):
    i = row["x"]["ply"]
    moves = row["x"]["moves"]
    choices = lines[i]
    if [m[0] for m in choices] != row["sf"] or choices[0][1] != max(m[1] for m in choices):
        raise ValueError("Candidate mismatch")
    best = value(choices[0][1])
    costs = {u: best - value(s) for u, s, _ in choices}
    child = chess.Board(row["x"]["history"][-1])
    child.push_uci(row["played"])
    if child.is_game_over():
        after = 0.0 if child.is_checkmate() else 0.5
    else:
        after = value(lines[i + 1][0][1])
    return [costs.get(u, -1.0) for u in moves], best + after - 1


def events(rows):
    games = november()
    validate(games, NOV, PLAN)
    lookup = {identity(g["site"]): g for g in games}
    active = lines = None
    width = max(len(row["x"]["moves"]) for row in rows)
    cost = np.full((len(rows), width), -1.0)
    drop = np.zeros(len(rows))
    index = np.zeros(len(rows), int)
    for j, row in enumerate(rows):
        if active != row["game"]:
            active = row["game"]
            lines, _ = records(lookup[active], NOV)
        costs, drop[j] = labels(row, lines)
        cost[j, : len(costs)] = costs
        index[j] = row["x"]["moves"].index(row["played"])
    return cost, drop, index


def study(ids, probs, index, bad, keep, confirm):
    sites, groups = np.unique(ids[keep], return_inverse=True)
    event = bad[np.arange(len(ids)), index] & confirm
    eligible = keep & bad.any(axis=1)
    result = dict(
        games=len(sites),
        turns=int(sum(keep)),
        opportunities=int(sum(eligible)),
        observed=int(sum(event[keep])),
        rate=by_game(groups, event[keep]).mean(),
    )
    brier = {}
    hits = {}
    for name, p in probs.items():
        pred = (p * bad).sum(axis=1)[keep]
        best = np.where(bad, p, -np.inf).argmax(axis=1)
        hit = (best == index) & event
        loss = by_game(groups, (pred - event[keep]) ** 2)
        brier[name] = loss
        hits[name] = by_game(groups, hit[keep])
        result[name] = dict(
            rate=by_game(groups, pred).mean(), brier=loss.mean(), found=int(sum(hit[keep]))
        )
    for first, second in [("maia3", "maia"), ("both", "maia3")]:
        result[first + "_vs_" + second] = dict(
            brier=interval(brier[first] - brier[second]), found=interval(hits[first] - hits[second])
        )
    return result


def checked_sample():
    verify_inputs()
    return read_rows("november")


def run():
    rows, source = checked_sample()
    p = {k: matrix(k, rows, "november", source) for k in NAMES}
    costs, drop, index = events(rows)
    ids = np.array([r["game"] for r in rows])
    full = np.array([len(r["sf"]) == len(r["x"]["moves"]) for r in rows])
    all_turns = np.ones(len(rows), bool)
    out = {}
    for cut in (5, 15):
        bad = costs >= cut / 100
        out[str(cut)] = {
            k: study(ids, p, index, bad, keep, confirm)
            for k, keep, confirm in [
                ("listed", all_turns, all_turns),
                ("complete", full, all_turns),
                ("confirmed", all_turns, drop >= cut / 100),
            ]
        }
    save("mistakes", out)


if __name__ == "__main__":
    run()
