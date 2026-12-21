"""Paired test of the fixed private forecast, warning and move policy."""

import json
from pathlib import Path

import numpy as np
from candidate_replay import CACHE, CHECKS, ROOT, digest, load, sources
from clock_v62 import MODEL as SHORT
from compact_reports import write_report
from next_fresh import predictions
from next_fresh_sample import ROOT as EARLIER
from next_policy import by_game, candidate_arrays, independent_games, interval, scores
from next_policy_data import identity
from next_policy_models import neural
from next_score import MODEL, paired, player_interval
from next_time import live
from next_warning import designs
from sample_v5 import group_id
from sample_v6 import WINDOWS, read
from scipy.special import expit

from swindlefish.data.extract import parse_headers
from swindlefish.winprob.clock_v62 import clock_risk
from swindlefish.winprob.mistake import value

REPORT = Path("docs/candidate-results.json")


def check(reference, actual, tolerance=1e-9):
    reference, actual = np.asarray(reference), np.asarray(actual)
    if reference.shape != actual.shape or not np.allclose(
        reference, actual, atol=tolerance, rtol=0
    ):
        raise ValueError(f"Parity failure, max error {np.max(abs(actual - reference))}")
    return float(np.max(abs(actual - reference)))


def independent():
    """Post-hoc sensitivity to accounts recurring in or across sampled windows."""
    earlier, participants = set(), {}
    for i in range(WINDOWS):
        for line in Path(f"data/v5/raw/2026-11-{i}.jsonl").read_text().splitlines():
            g = json.loads(line)
            earlier.update((g["white_id"], g["black_id"]))
        for path in (
            Path(f"data/v6/windows/2026-09-{i}.zst"),
            Path(f"data/v6/windows/2026-10-{i}.zst"),
            Path(f"data/v61/windows/2026-11-{i}.zst"),
            EARLIER / f"{i}.zst",
            ROOT / f"{i}.zst",
        ):
            for text in read(path):
                h = parse_headers(text.partition("\n\n")[0])
                pair = {group_id(h[side]) for side in ("White", "Black")}
                if path.parent == ROOT:
                    participants[identity(h["Site"])] = pair
                else:
                    earlier.update(pair)
    return independent_games(earlier, participants)


def clock_test(f, results, people, independent_ids):
    weights = json.loads(Path("docs/next-time.json").read_text())["score_weights"]
    check(weights[3:5], results["slopes"], 0)
    ref, candidate, _ = predictions(f, weights)
    flag = clock_risk(MODEL, json.loads(SHORT.read_text()), f)
    app, board, timeout = np.asarray(results["scores"]).T
    error = max(check(candidate, app), check(live(f, candidate, flag), board), check(flag, timeout))
    no_inc = f["increment"].to_numpy() == 0
    general = f["general"].to_numpy()
    low = f["stm_clock"].to_numpy() < 3
    played = ~f["flagged"].to_numpy()
    use = low & no_inc & played
    unchanged = ~no_inc | ((f["stm_clock"].to_numpy() >= 10) & (f["opp_clock"].to_numpy() >= 10))
    check(ref[unchanged], app[unchanged])
    primary = f.filter(use)
    distinct = use & np.array([identity(s) in independent_ids for s in f["site"]])

    def describe(mask):
        rows = f.filter(mask)
        return dict(
            rating=float(rows["stm_rating"].mean()),
            base=float(rows["base_seconds"].mean()),
            opponent_seconds=float(rows["opp_clock"].mean()),
            loss=paired(rows, ref[mask], app[mask])["turn"],
        )

    live_mask = no_inc & low
    by_window = []
    for w in sorted(set(f["window"])):
        mask = use & (f["window"].to_numpy() == w)
        metric = paired(f.filter(mask), ref[mask], app[mask])
        by_window.append(dict(window=w, turns=metric["rows"], delta=metric["turn"]["delta"]))
    return dict(
        rows=len(f),
        max_error=error,
        unchanged=int(unchanged.sum()),
        primary=paired(primary, ref[use], app[use]),
        independent=describe(distinct),
        other=describe(use & ~distinct),
        player_ci=player_interval(primary, ref[use], app[use], people, equal_games=False),
        live=paired(f.filter(live_mask), live(f, ref, flag)[live_mask], board[live_mask]),
        general=paired(f.filter(general), ref[general], app[general]),
        windows=by_window,
    )


def verify_policy(rows, p, checks):
    import torch

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    inputs = [r["x"] for r in rows] + CHECKS
    wasm = [a[: len(r["x"]["moves"])] for r, a in zip(rows, p, strict=True)]
    for x, q in zip(CHECKS, checks, strict=True):
        if sorted(q) != x["moves"]:
            raise ValueError("Special moves differ")
        wasm.append([q[m] for m in x["moves"]])
    worst, different = 0, 0
    for ref, actual in zip(neural(inputs, "maia3"), wasm, strict=True):
        worst = max(worst, check(ref, actual, 2e-5))
        different += int(np.argmax(ref) != np.argmax(actual))
    return dict(cases=len(inputs), special=len(CHECKS), max_error=worst, first_disagree=different)


def compare(groups, old, new):
    a = by_game(groups, old)
    b = by_game(groups, new)
    return dict(trial=a.mean(), candidate=b.mean(), paired=interval(b - a))


def policy_test(rows, result, independent_ids):
    ids, group = np.unique([r["game"] for r in rows], return_inverse=True)
    compact = [dict(r, sf=[m[0] for m in r["sf"]]) for r in rows]
    y, legal, rank = candidate_arrays(compact)
    costs = np.full(legal.shape, -1.0)
    for i, row in enumerate(rows):
        best = max(cp for _, cp, _ in row["sf"])
        for u, cp, _ in row["sf"]:
            costs[i, row["x"]["moves"].index(u)] = value(best) - value(cp)
    p, estimates, metrics = {}, {}, []
    for j, name in enumerate(("maia", "maia3")):
        choices = [pair[j] for pair in result["predictions"]]
        a = np.zeros(legal.shape)
        for i, (entry, row) in enumerate(zip(choices, rows, strict=True)):
            a[i, legal[i]] = entry["p"]
            if entry["first"] not in compact[i]["sf"]:
                raise ValueError("Displayed move missing from the list")
            top = row["x"]["moves"].index(entry["first"])
            if a[i, top] != a[i, rank[i] > 0].max():
                raise ValueError("Different candidate ranking")
        p[name] = a
        estimates[name] = np.array([e["risk"] for e in choices])
        metric = scores(a, y, legal, rank > 0)
        metric["restricted_first"] = np.array(
            [entry["first"] == row["played"] for entry, row in zip(choices, rows, strict=True)]
        )
        metrics.append(metric)
    parity = verify_policy(rows, p["maia3"], result["checks"])
    moves = {
        k: compare(group, metrics[0][k], metrics[1][k])
        for k in ["first", "top3", "nll", "restricted_first"]
    }
    trial, candidate = estimates["maia"], estimates["maia3"]
    weights = json.loads(Path("docs/next-warning.json").read_text())["weights"]
    check(weights["maia3"], result["warning"], 0)
    calculated = {k: expit(x @ weights[k]) for k, x in designs(trial, costs, p).items()}
    parity["risk_error"] = check(calculated["maia3"], candidate)
    truth = np.array(
        [value(before) - value(after) > 0.05 for before, after in (r["judge"] for r in rows)]
    ).astype(float)
    covered = rank[np.arange(len(y)), y] > 0
    loss = (candidate - truth) ** 2
    diagnostics = {
        k: compare(group, (calculated[k] - truth) ** 2, loss)
        for k in ["scale", "maia", "maia3_omitted"]
    }
    distinct = np.array([r["game"] in independent_ids for r in rows])
    games, g = np.unique(group[distinct], return_inverse=True)
    return dict(
        independent=dict(
            games=len(games),
            turns=int(distinct.sum()),
            first=compare(g, metrics[0]["first"][distinct], metrics[1]["first"][distinct]),
            brier=compare(g, ((trial - truth) ** 2)[distinct], loss[distinct]),
        ),
        games=len(ids),
        turns=len(rows),
        errors=int(truth.sum()),
        omitted=int((~covered).sum()),
        omitted_errors=int(truth[~covered].sum()),
        parity=parity,
        moves=moves,
        observed=by_game(group, truth).mean(),
        warning=compare(group, trial, candidate),
        brier=compare(group, (trial - truth) ** 2, loss),
        controls=diagnostics,
    )


def run():
    prior, f, rows, people = load()
    if json.loads((ROOT / "replay.json").read_text()) != dict(
        inputs=sources(), output=digest(CACHE)
    ):
        raise ValueError("Stale replay")
    result = json.loads(CACHE.read_text())
    independent_ids, accounts = independent()
    if not independent_ids:
        raise ValueError("Missing independent players")
    report = dict(
        prior=prior,
        accounts=accounts,
        games=len(people),
        clocks=clock_test(f, result, people, independent_ids),
        decisions=policy_test(rows, result, independent_ids),
    )
    write_report(REPORT, report)
    print(REPORT)


if __name__ == "__main__":
    run()
