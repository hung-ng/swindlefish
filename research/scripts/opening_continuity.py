"""Select an opening correction on old panels, then test it on new games."""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
import polars as pl
from compact_reports import write_report
from opening_fit import STUDY, load, offsets, shifts, taper
from opening_replay import GAME, TRAJECTORIES, check_games, replay_exits, run, valid_through
from opening_sample import REPLICATION, REPORTS, ROOT, paths
from opening_score import compare
from opening_search import BOOK, standard
from rows_v6 import ENGINE
from scipy.special import logit
from score_replay_v62 import digest

C = pl.col
CHOICE = TRAJECTORIES / "candidate.json"
PROTOCOL = Path("docs/opening-protocol.md")
REPORT = REPORTS / "opening-continuity.json"
REPLICA_SELECTION = TRAJECTORIES / "replication.sha256"
# First adjusted half-move and last half-move with a limit on the live update.
METHODS = {
    "early": (1, 0),
    "early_entry": (1, 3),
    "late_entry": (3, 3),
    "early_bounded": (1, 6),
    "late_bounded": (3, 6),
}


def positions(sample):
    f = (
        load(sample, TRAJECTORIES)
        .filter(C("n") <= 6)
        .select(
            *GAME,
            "game",
            "window",
            "n",
            "opening",
            "p",
            "y",
            "reviewed_white",
            cell=pl.concat_str("n", "wide", separator="/"),
        )
        .sort("game", "n")
    )
    # Prefixes must start at zero and stop at the first unavailable position.
    n = f["n"].to_numpy()
    start = np.r_[True, np.diff(f["game"].to_numpy()) != 0]
    if not np.array_equal(start, n == 0) or not np.all(np.diff(n)[~start[1:]] == 1):
        raise ValueError("Incomplete opening trajectory")
    return f


def calibrate(f):
    f = f.filter(C("n") > 0)
    z, y = logit(f["p"].to_numpy()), f["y"].to_numpy()
    model = {"overall": shifts(z, y, f["cell"].to_numpy(), 0)}
    model["shared"] = shifts(z + offsets(f, model, "overall"), y, f["opening"].to_numpy(), 50)
    old = json.loads((ROOT / "fit.json").read_text())
    for group, params in model.items():
        if any(abs(params[k] - v) > 1e-10 for k, v in old[group].items()):
            raise ValueError("The earlier October calibration did not reproduce")
    return model


def bounded_step(previous, p, adjusted, target):
    change = p - (1 - previous)
    before = 1 - adjusted
    a, b = before + change, before + 0.5 * change
    return np.clip(target, np.minimum(a, b), np.maximum(a, b))


def limit_updates(p, target, n, start, through):
    """Keep the sign and between half and all of each original score change."""
    out = np.where(n >= start, target, p)
    for ply in range(start, through + 1):
        i = np.flatnonzero(n == ply)
        # Both series describe the last mover. Flip the previous reading.
        out[i] = bounded_step(p[i - 1], p[i], out[i - 1], target[i])
    if not np.all((out > 0) & (out < 1) & (abs(out - p) <= 0.02 + 1e-12)):
        raise ValueError("Infeasible opening correction")
    return out


def forecasts(f, model, methods, control=False):
    p, n = f["p"].to_numpy(), f["n"].to_numpy()
    # The first two half-moves use the same half-strength shift as half-move 3.
    scale_at = np.maximum(n, 3)
    target = taper(p, offsets(f, model, "shared"), scale_at)
    scores = {"taper": np.where(n >= 3, target, p)}
    for k in methods:
        scores[k] = limit_updates(p, target, n, *METHODS[k])
    if control:
        (chosen,) = methods
        overall = taper(p, offsets(f, model, "overall"), scale_at)
        scores["overall"] = limit_updates(p, overall, n, *METHODS[chosen])
    return scores


def scored(f, model, methods, control=False):
    cols = forecasts(f.select("n", "opening", "cell", "p"), model, methods, control)
    f = f.with_columns(**{k: pl.Series(v) for k, v in cols.items()})
    return f.with_columns(**{k + "_step": C(k) - (1 - C(k).shift(1)) for k in ["p", *cols]}).filter(
        C("n") > 0
    )


def swings(f, names):
    base = f["p_step"].to_numpy()
    threshold = 0.05 + 1e-12
    metrics = {}
    for name in names:
        step = f[name + "_step"].to_numpy()
        large = abs(step) > threshold
        metrics[name] = dict(
            mean_abs=float(100 * abs(step).mean()),
            over_five=int(large.sum()),
            new=int((large & (abs(base) <= threshold)).sum()),
            reversed=int((step * base < -1e-12).sum()),
            amplified=int((abs(step) > abs(base) + 1e-12).sum()),
        )
    return dict(turns=len(f), scores=metrics)


def develop(sample, model):
    f = scored(positions(sample), model, list(METHODS))
    names = ["p", "taper", *METHODS]
    return dict(
        main=compare(f, names),
        later=compare(f.filter(STUDY), names),
        steps=swings(f, names),
        by_ply={str(i): swings(f.filter(C("n") == i), names) for i in range(1, 7)},
    )


def choose(panels):
    def eligible(k):
        return all(
            p["steps"]["scores"][k]["new"] == 0
            and p["main"]["vs_base"][k]["loss"][0] < 0
            and p["later"]["vs_base"][k]["loss"][0] < 0
            for p in panels.values()
        )

    def total_change(k):
        return sum(p["main"]["turns"] * p["main"]["vs_base"][k]["loss"][0] for p in panels.values())

    candidates = [k for k in METHODS if eligible(k)]
    fallback = [k for k, (_, stop) in METHODS.items() if stop == 6]
    return min(candidates or fallback, key=total_change), candidates


def inputs():
    return {
        p.name: digest(p)
        for p in (
            PROTOCOL,
            ENGINE,
            BOOK,
            Path("app/src/model/modelV61.json"),
            Path("app/bench/openings.mjs"),
        )
    }


def select():
    model = calibrate(positions("october"))
    panels = {s: develop(s, model) for s in ("november", "confirm")}
    name, eligible = choose(panels)
    choice = dict(name=name, eligible=eligible, inputs=inputs(), model=model, panels=panels)
    write_report(CHOICE, choice)
    if REPLICATION:
        REPLICA_SELECTION.write_text(digest(CHOICE) + "\n")
    print(name, "selected from", eligible)
    for s, panel in panels.items():
        print(s, "loss change in millionths, later change, new swings")
        for k in ["taper", *METHODS]:
            print(
                k,
                *(round(panel[q]["vs_base"][k]["loss"][0] * 1e6, 2) for q in ("main", "later")),
                panel["steps"]["scores"][k]["new"],
            )


def prepare(samples):
    if json.loads(BOOK.read_text())["engine"] != digest(ENGINE):
        raise ValueError("Stockfish has changed")
    check_games(samples[-1])
    subprocess.run(["node", "bench/openings.mjs", "--build"], cwd="app", check=True)
    for sample in samples:
        run(sample, trajectory=True)


def exit_steps(f, exits, names):
    key = [*GAME, "n"]
    previous = f.select(*key, *names)
    matched = exits.select(*GAME, C("n") - 1, after=C("p")).join(previous, on=key, validate="1:1")
    if len(matched) != len(exits):
        raise ValueError("Missing final adjusted position before exit")
    return matched.with_columns(
        **{k + "_step": C("after") - (1 - C(k)) for k in names}
    ).with_columns(n=C("n") + 1)


def validate(choice):
    name = choice["name"]
    f = scored(positions("holdout"), choice["model"], [name], control=True)
    names = ["p", "taper", name, "overall"]
    comparisons = [(name, "taper"), (name, "overall")]
    source = pl.scan_parquet(paths("holdout")).filter(standard())
    eligible = {str(i): source.select(valid_through(i).sum()).collect().item() for i in range(1, 7)}
    october = pl.read_parquet(paths("october"), columns=["white", "black"])
    seen = pl.concat([october[k] for k in ("white", "black")]).unique().implode()
    tests = {
        "review_white": C("reviewed_white"),
        "review_black": ~C("reviewed_white"),
        "unseen_october": ~C("white").is_in(seen) & ~C("black").is_in(seen),
        "large_changes": C("p_step").abs() > 0.05 + 1e-12,
        "nf3": C("opening") == "e4 e5 Nf3",
        "bc4": C("opening") == "e4 e6 Bc4",
    }
    split = {k: compare(f.filter(c), ["p", name]) for k, c in tests.items()}
    by_ply = {}
    for i in range(1, 7):
        part = f.filter(C("n") == i)
        by_ply[str(i)] = dict(
            eligible=eligible[str(i)],
            accuracy=compare(part, ["p", name]),
            steps=swings(part, names),
        )
    exits = exit_steps(f, pl.read_parquet(TRAJECTORIES / "exits.parquet"), names)
    out = dict(
        main=compare(f, names, comparisons),
        later=compare(f.filter(STUDY), names, comparisons),
        steps=swings(f, names),
        by_ply=by_ply,
        splits=split,
        exits=swings(exits, names),
        exit_ply={str(i): swings(exits.filter(C("n") == i), names) for i in range(2, 8)},
    )
    write_report(TRAJECTORIES / "holdout.json", out)
    for k in ("main", "later"):
        print(k, out[k]["turns"], out[k]["vs_base"][name])
    print("exits", out["exits"])
    return out


def publish(choice, result):
    dev = {}
    for key, panel in choice["panels"].items():
        dev[key] = dict(
            turns=panel["main"]["turns"],
            later_turns=panel["later"]["turns"],
            methods={
                k: dict(
                    loss=panel["main"]["vs_base"][k]["loss"][0],
                    later=panel["later"]["vs_base"][k]["loss"][0],
                    new=panel["steps"]["scores"][k]["new"],
                )
                for k in ("taper", *METHODS)
            },
        )
    report = dict(
        selected=choice["name"],
        eligible=choice["eligible"],
        inputs=choice["inputs"],
        development=dev,
        holdout=result,
    )
    write_report(REPORT, report)


def read_choice():
    choice = json.loads(CHOICE.read_text())
    if choice["inputs"] != inputs():
        raise ValueError("Opening study inputs changed after selection")
    if choose(choice["panels"]) != (choice["name"], choice["eligible"]):
        raise ValueError("Opening method differs from the selection rule")
    return choice


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["develop", "validate"])
    if parser.parse_args().stage == "develop":
        prepare(["october", "november", "confirm"])
        select()
    else:
        frozen = read_choice()
        prepare(["holdout"])
        replay_exits("holdout")
        publish(frozen, validate(frozen))
