"""Compare human reply risk, adaptive opening forecasts and mate-aware returns."""

import argparse
import json
from pathlib import Path

import numpy as np
import polars as pl
from compact_reports import write_report
from opening_continuity import CHOICE, prepare, swings
from opening_defense import FIT, FITS, PLAN, RISKS, forecast, inputs, panel
from opening_followup import follow_exits, sources
from opening_games import (
    account,
    audit,
    candidate,
    check_prefixes,
    check_sample,
    full_games,
    measure,
)
from opening_replay import GAME, TRAJECTORIES, check_games
from opening_sample import REPORTS
from opening_score import groups, paired
from opening_short import QUEEN_MATE, with_mate_flags
from score_replay_v62 import digest
from validate_v5 import losses

C = pl.col
BASE = "early_bounded"
HASH_SAMPLE = C("id").str.slice(3, 2).str.contains("^0[0-7]$")
CERTAIN = (C("live") < 16) | C("mate_exit")
SELECTED = CERTAIN | HASH_SAMPLE
TRAILS = TRAJECTORIES / "tactics-exits.parquet"
STAMP = TRAILS.with_suffix(".json")
REPORT = REPORTS / "opening-tactics.json"
SELECTION = Path("docs/opening-selection.json")
METHODS = (*FITS, "reset", "combined")


def verify_selection():
    """Check the original two fits before using them on another month."""
    selected = json.loads(SELECTION.read_text())["candidates"]
    files = {BASE: CHOICE, "equal": FIT}
    if selected.keys() != files.keys():
        raise ValueError("Unexpected opening candidates")
    for name, path in files.items():
        record = selected[name]
        if path.name != record["source"] or digest(path) != record["sha256"]:
            raise ValueError(f"{name} differs from the November selection")


def roster(model):
    source = sources("tactics")
    check_sample(source, pl.lit(True))
    hangs = {line + " " + reply for line, info in model["lines"].items() for reply in info["mate"]}
    # Eligibility for extra searches never enters a prediction.
    moves = C("played").str.split(" ")
    return source.with_columns(
        mate_exit=pl.any_horizontal(
            (C("live") >= n) & moves.list.head(n).list.join(" ").is_in(hangs) for n in range(2, 8)
        )
    ).with_columns(pgn=pl.when(SELECTED).then(C("pgn")))


def open_sample(choice, model):
    source = roster(model)
    selected = full_games(source)
    f = panel("tactics", model["lines"], choice["model"])
    active = forecast(f, model, choice["model"])
    check_prefixes(source, active, model["lines"])
    print(len(source), "games,", len(selected), "selected,", len(active), "positions", flush=True)
    return source, selected, active


def search(choice, model, workers):
    prepare(["tactics"])
    _, selected, active = open_sample(choice, model)
    extra = follow_exits(selected, active, BASE, workers=workers, track=FITS)
    extra.write_parquet(TRAILS)
    STAMP.write_text(json.dumps(dict(model=digest(FIT), trails=digest(TRAILS))) + "\n")


def reply_test(active, source, model, kind):
    """Score only observed defenses where this type of mistake is possible."""
    f = active.filter(C(kind + "_possible")).join(
        source.select(*GAME, "played"), on=GAME, validate="m:1"
    )
    moves = f.select(C("played").str.split(" ").list.get(C("n"))).to_series()
    y = np.array(
        [m in model["lines"][line][kind] for line, m in zip(f["opening"], moves, strict=True)],
        dtype=float,
    )
    pooled = np.full(len(f), model["references"][kind]["pooled"])
    line = f[kind + "_prior"].to_numpy()
    risk = f[kind + "_risk"].to_numpy()
    a, b, c = (losses(y, p) for p in (pooled, line, risk))
    cluster = groups(f)
    return dict(
        observations=len(f),
        events=int(y.sum()),
        actual=float(y.mean()),
        predicted=float(risk.mean()),
        pooled_loss=float(a.mean()),
        line_loss=float(b.mean()),
        rated_loss=float(c.mean()),
        line_vs_pooled=paired(b - a, cluster),
        rated_vs_line=paired(c - b, cluster),
        rated_vs_pooled=paired(c - a, cluster),
        squared_vs_line=paired((risk - y) ** 2 - (line - y) ** 2, cluster),
    )


def mate_flags(extra, selected):
    rows = extra.join(selected.select(*GAME, "moves", "mate_exit"), on=GAME, validate="m:1")
    if len(rows) != len(extra):
        raise ValueError("Missing continuation")
    rows = with_mate_flags(rows)
    first = rows.filter(C("n") == C("n").min().over(GAME))
    if not (first["mate"] == first["mate_exit"]).all():
        raise ValueError("Mating replies do not match the sampling stratum")
    return rows.drop("mate_exit")


def transitions(extra):
    """A reset on the current board also clears the residual on all subsequent boards."""
    extra = (
        extra.sort(*GAME, "n")
        .with_columns(seen=C("mate").cum_max().over(GAME), early_bounded=C("gradual"))
        .with_columns(
            prior=C("seen").shift(1, fill_value=False).over(GAME),
            reset=pl.when("seen").then(C("p")).otherwise(C("gradual")),
            combined=pl.when("seen").then(C("p")).otherwise(C("joint")),
        )
    )
    before = {k: C("previous_" + k) for k in FITS}
    before[BASE] = C("adjusted")
    for key, parent in [("reset", BASE), ("combined", "joint")]:
        before[key] = pl.when("prior").then(C("previous")).otherwise(before[parent])
    return extra.with_columns(**{k + "_step": C(k) + v - 1 for k, v in before.items()})


def totals(rows, phase):
    """One paired contribution per game. Missing phases contribute zero."""
    y = rows["y"].to_numpy()
    cols = {}
    for k in ("p", BASE, *METHODS):
        p = rows[k].to_numpy()
        if not np.all((p > 0) & (p < 1) & (abs(p - rows["p"].to_numpy()) <= 0.02 + 1e-12)):
            raise ValueError("Invalid forecast")
        cols[k + phase] = pl.Series(losses(y, p))
        cols[k + phase + "_brier"] = pl.Series((p - y) ** 2)
    return rows.select(*GAME, **cols).group_by(GAME).agg(pl.all().sum())


def difference(f, a, b):
    return f.with_columns(
        **{
            phase: C(a + phase) - C(b + phase)
            for phase in ("opening", "after", "opening_brier", "after_brier")
        }
    )


def weights(f):
    return np.where(f.select(CERTAIN).to_series().to_numpy(), 1, 32)


def compare(games, a, b):
    f = difference(games, a, b)
    result = measure(f, weights(f))
    direct = measure(f.filter(HASH_SAMPLE), 1)
    result["direct"] = direct["total"]
    result["direct_equal_game"] = direct["equal_game"]
    columns = dict(
        short=C("live") < 40,
        early=C("live") < 16,
        longer=C("live") >= 40,
        queen_mate=C("queen_mate"),
        threat=C("threat"),
    )
    for key, mask in columns.items():
        sub = f.filter(mask)
        delta = sub["opening"].to_numpy() + weights(sub) * sub["after"].to_numpy()
        result[key] = paired(delta / sub["live"].to_numpy(), groups(sub))
    return result


def stability(f, names):
    result = swings(f, ["p", *names])
    for k in names:
        amplification = f[k + "_step"].abs() - f["p_step"].abs()
        result["scores"][k]["largest_amplification"] = max(0.0, 100 * amplification.max())
    return result


def passed(results, steps):
    main = results["combined"]
    safe = all(
        metrics["amplified"] == metrics["reversed"] == metrics["new"] == 0
        for metrics in (steps[p]["scores"]["combined"] for p in ("opening", "return"))
    )
    return bool(safe and main["total"][2] < 0 and main["direct"][0] < 0 and main["short"][0] <= 0)


def white_means(f):
    """Compare the direction of the adjustments from a fixed seat."""
    white = f["n"].to_numpy() % 2 == 1
    values = {}
    for k in ("p", BASE, *FITS, "y"):
        p = f[k].to_numpy()
        values[k] = float(np.where(white, p, 1 - p).mean())
    return values


def outcome_splits(active):
    rating = (C("wr") + C("br")) / 2
    tests = {
        "all": pl.lit(True),
        "short": C("live") < 40,
        "longer": C("live") >= 40,
        "mate_possible": C("mate_possible"),
        "costly_possible": C("costly_possible"),
        "low": rating < 1400,
        "middle": (rating >= 1400) & (rating < 1800),
        "high": rating >= 1800,
        "review_white": C("reviewed_white"),
        "review_black": ~C("reviewed_white"),
    }
    result = {}
    for key, mask in tests.items():
        sub = active.filter(mask)
        y = sub["y"].to_numpy()
        cluster = groups(sub)
        ref = losses(y, sub[BASE].to_numpy())
        result[key] = dict(
            turns=len(sub),
            white=white_means(sub),
            baseline=float(ref.mean()),
            **{k: paired(losses(y, sub[k].to_numpy()) - ref, cluster) for k in FITS},
        )
    return result


def score(choice, model):
    if json.loads(STAMP.read_text()) != dict(model=digest(FIT), trails=digest(TRAILS)):
        raise ValueError("The fitted model and continuation cache do not match")
    check_games("tactics")
    source, selected, active = open_sample(choice, model)
    active = active.with_columns(
        reset=C(BASE),
        reset_step=C(BASE + "_step"),
        combined=C("joint"),
        combined_step=C("joint_step"),
    )
    extra = transitions(mate_flags(pl.read_parquet(TRAILS), selected))
    # Verify coverage for the union of active variants before computing any contrasts.
    account(source, active, extra, BASE)
    checks = audit(source, active, extra, choice, folder=TRAJECTORIES / "tactics-review", plan=PLAN)
    threat = active.group_by(GAME).agg(threat=C("mate_possible").any())
    endings = full_games(sources("tactics").filter(C("live") < 40)).select(
        *GAME, queen_mate=QUEEN_MATE
    )
    games = (
        source.select(*GAME, "window", "live", "mate_exit")
        .with_row_index("game")
        .join(threat, on=GAME, how="left", validate="1:1")
        .join(endings, on=GAME, how="left", validate="1:1")
        .join(totals(active, "opening"), on=GAME, how="left", validate="1:1")
        .join(totals(extra, "after"), on=GAME, how="left", validate="1:1")
        .fill_null(0)
        .fill_null(False)
    )
    results = {k: compare(games, k, BASE) for k in METHODS}
    contrasts = {
        "tactical_added": compare(games, "joint", "adaptive"),
        "adaptive_added": compare(games, "joint", "tactical"),
        "reset_added": compare(games, "combined", "joint"),
        "prior_vs_v61": compare(games, BASE, "p"),
        "equal_vs_v61": compare(games, "equal", "p"),
        "combined_vs_v61": compare(games, "combined", "p"),
    }
    steps = {
        "opening": stability(active, [BASE, *METHODS]),
        "return": stability(extra, [BASE, *METHODS]),
    }
    now = extra.filter(C("mate"))
    report = dict(
        protocol=digest(PLAN),
        model=digest(FIT),
        training_turns=model["turns"],
        reference=model["references"],
        audit=checks,
        sample=dict(
            games=len(games),
            short=games.filter(C("live") < 40).height,
            early=games.filter(C("live") < 16).height,
            threat=games["threat"].sum(),
            queen_mate=games["queen_mate"].sum(),
            direct=games.filter(HASH_SAMPLE).height,
            followed=len(selected),
            followed_turns=selected["live"].sum(),
            mate_exit=games["mate_exit"].sum(),
        ),
        replies={kind: reply_test(active, source, model, kind) for kind in RISKS},
        outcomes=outcome_splits(active),
        comparisons=results,
        contrasts=contrasts,
        mate=dict(
            turns=len(now),
            changed=(abs(now[BASE] - now["p"]) > 1e-12).sum(),
            actual=1 - now["y"].mean(),
            forecast={k: 1 - now[k].mean() for k in ("p", BASE, "joint", "combined")},
        ),
        steps=steps,
        passed=passed(results, steps),
    )
    write_report(REPORT, report)
    print(report["sample"], "passed", report["passed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("search", "score", "verify"))
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 11))
    args = parser.parse_args()
    model = json.loads(FIT.read_text())
    if model["inputs"] != inputs():
        raise ValueError("The fitted defense inputs changed")
    choice = candidate()
    if args.stage == "verify":
        verify_selection()
        print("Verified the November early_bounded and equal fits")
    elif args.stage == "search":
        search(choice, model, args.workers)
    else:
        score(choice, model)
