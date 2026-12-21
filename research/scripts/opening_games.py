"""Validate the frozen gradual return on complete games with no ply cutoff."""

import argparse
import json
import math
from pathlib import Path

import chess
import numpy as np
import polars as pl
from compact_reports import write_report
from grading_search import run as search_all
from opening_continuity import (
    CHOICE,
    REPLICA_SELECTION,
    positions,
    prepare,
    read_choice,
    scored,
    swings,
)
from opening_followup import follow_exits, loss_change, sources
from opening_replay import GAME, TRAJECTORIES, check_games
from opening_return import full_positions
from opening_sample import REPLICATION, REPORTS, identity
from opening_score import groups, paired
from opening_search import BOOK
from replay_v62 import sample
from rows_v6 import parse
from score_replay_v62 import digest

C = pl.col
TRAILS = TRAJECTORIES / "complete-exits.parquet"
PROTOCOL = Path("docs/opening-games-protocol.md")
REPORT = REPORTS / "opening-games.json"
RATE = 8
ONE_IN_EIGHT = C("id").str.slice(3, 1).is_in(["0", "1"])


def candidate():
    if REPLICATION:
        if (
            not REPLICA_SELECTION.exists()
            or digest(CHOICE) != REPLICA_SELECTION.read_text().strip()
        ):
            raise ValueError("Run opening_continuity.py develop in replication mode first")
    elif digest(CHOICE) not in PROTOCOL.read_text():
        raise ValueError("Selection differs from the published run. See docs/opening-games.md")
    choice = read_choice()
    if choice["name"] != "early_bounded":
        raise ValueError("Expected the early bounded candidate")
    return choice


def check_sample(source, sampled=ONE_IN_EIGHT):
    if len(source.filter(sampled != C("pgn").is_not_null())):
        raise ValueError("Missing or unexpected complete games")

    # The November grading study took these 250 games from each of eight windows.
    earlier = [identity(g["site"]) for g in sample(250, offset=48)]
    if source.filter(C("id").is_in(earlier)).height:
        raise ValueError("Overlap with previous full-game reviews")


def check_prefixes(source, active, lines):
    """A missing replay must not count as an opening outside the list."""
    counts = {tuple(row[:-1]): row[-1] for row in active.group_by(GAME).len().iter_rows()}
    for *game, line in source.select(*GAME, "line").iter_rows():
        moves = line.split()
        expected = 0
        for n in range(1, len(moves) + 1):
            if " ".join(moves[:n]) not in lines:
                break
            expected = n
        if counts.pop(tuple(game), 0) != expected:
            raise ValueError("Missing or unexpected opening forecast")
    if counts:
        raise ValueError("Opening forecast outside the sample")


def full_games(source):
    sample = source.filter(C("pgn").is_not_null())
    moves, clocks, mates = [], [], []
    for row in sample.select("pgn", "live", "line", "result", "wr", "br").iter_rows(named=True):
        game = parse(row["pgn"])
        if (
            game is None
            or len(game["moves"]) != row["live"] + 1
            or game["white_elo"] != row["wr"]
            or game["black_elo"] != row["br"]
            or 2 * game["white_score"] - 1 != row["result"]
            or " ".join(game["moves"][:-1][:6]) != row["line"]
        ):
            raise ValueError("Opening and complete game disagree")
        board = chess.Board()
        for move in game["moves"]:
            board.push_san(move)
        mate = board.is_checkmate()
        if mate and row["result"] != (-1 if board.turn else 1):
            raise ValueError("Checkmate and recorded outcome disagree")
        mates.append(game["moves"][-1] if mate else None)
        moves.append(game["moves"][:-1])
        clocks.append([int(c) for c in game["clock"][:-1]])
    return sample.with_columns(
        moves=pl.Series(moves),
        clocks=pl.Series(clocks),
        mating_move=pl.Series(mates, dtype=pl.String),
    )


def search_games(choice, workers):
    prepare(["complete"])
    source = sources("complete")
    check_sample(source)
    print(len(source), "eligible games", flush=True)
    sample = full_games(source)
    print(len(sample), "complete games,", sample["live"].sum(), "live positions", flush=True)
    name = choice["name"]
    active = scored(positions("complete"), choice["model"], [name])
    extra = follow_exits(sample, active, name, workers=workers)
    extra.write_parquet(TRAILS)


def audit_roster(source):
    selected = (
        source.filter(C("pgn").is_not_null() & (C("window") % 4 == 0))
        .sort("id")
        .group_by("window")
        .first()
        .sort("window")
    )
    jobs = []
    for window, text, white, live, result in selected.select(
        "window", "pgn", "reviewed_white", "live", "result"
    ).iter_rows():
        jobs.append(
            dict(id=f"w{window:02}", pgn=text, white=white, plies=live + 1, result=(1 + result) / 2)
        )
    if len(jobs) != 8:
        raise ValueError("Missing full-review audit games")
    return selected, jobs


def audit(source, active, extra, choice, *, folder=TRAJECTORIES / "full-review", plan=PROTOCOL):
    """Independently reconstruct every state in eight games, even after convergence."""
    selected, jobs = audit_roster(source)
    search_all(jobs, folder, 2, plan=plan)
    full = full_positions([(j, parse(j["pgn"])["moves"]) for j in jobs], folder)
    names = {j["id"]: i for j, i in zip(jobs, selected["id"], strict=True)}
    compared = pl.concat(
        [
            active.select("id", "n", "p", value=C(choice["name"])),
            extra.select("id", "n", "p", value=C("gradual")),
        ]
    ).filter(C("id").is_in(selected["id"].implode()))
    expected = {(i, n): (p, q) for i, n, p, q in compared.iter_rows()}
    checked = later = 0
    model = choice["model"]
    # Use a White-perspective scalar calculation independent of the vectorized replay.
    previous = residual = 0.0
    for row in full.iter_rows(named=True):
        n, p = row["n"], row["p"]
        white = p if n % 2 else 1 - p
        if n == 0:
            previous, residual = white, 0.0
            continue
        desired = 0.0
        if row["active"]:
            shift = model["overall"][row["cell"]] + model["shared"].get(row["opening"], 0.0)
            shift = max(-1.5, min(1.5, shift)) * (0.75 if n in (4, 5) else 0.5)
            target = p / (p + (1 - p) * math.exp(-shift))
            desired = max(-0.02, min(0.02, target - p)) * (1 if n % 2 else -1)
        half = (previous - white) / 2
        residual += max(min(0.0, half), min(max(0.0, half), desired - residual))
        previous = white
        key = names[row["game"]], n
        if key in expected:
            base, corrected = expected.pop(key)
            if (
                abs(p - base) > 1e-12
                or abs(residual - (corrected - base) * (1 if n % 2 else -1)) > 1e-12
            ):
                raise ValueError("Full review differs from opening replay")
            checked += 1
        else:
            if row["active"] or abs(residual) > 1e-12:
                raise ValueError("A later position still needs correction")
            later += 1
    if expected or checked + later != selected["live"].sum():
        raise ValueError("Incomplete full-game audit")
    return dict(games=len(jobs), compared=checked, identical_tail=later)


def contributions(f, key, label):
    return (
        f.with_columns(loss_change(f, key), brier=(C(key) - C("y")) ** 2 - (C("p") - C("y")) ** 2)
        .group_by(GAME)
        .agg(
            C("delta").sum().alias(label),
            C("brier").sum().alias(label + "_brier"),
            pl.len().alias(label + "_count"),
        )
    )


def account(source, active, extra, name):
    """Keep every game, including games with no supported opening or no departure."""
    source = source.drop("line").with_columns(complete=C("pgn").is_not_null()).drop("pgn")
    ends = (
        extra.sort("n")
        .group_by(GAME)
        .agg(
            first=C("n").min(),
            last=C("n").max(),
            outstanding=C("different").last(),
            duration=C("different").sum(),
            distinct=C("n").n_unique(),
        )
    )
    f = (
        source.with_row_index("game")
        .join(contributions(active, name, "opening"), on=GAME, how="left", validate="1:1")
        .join(contributions(extra, "gradual", "after"), on=GAME, how="left", validate="1:1")
        .join(ends, on=GAME, how="left", validate="1:1")
        .fill_null(0)
        .with_columns(C("outstanding").fill_null(False))
    )
    before, after = C("opening_count"), C("after_count")
    needs_exit = C("complete") & (before > 0) & (before < C("live"))
    if f["opening_count"].sum() != len(active) or f["after_count"].sum() != len(extra):
        raise ValueError("Prediction outside the game roster")
    invalid = (before + after > C("live")) | (needs_exit != (after > 0))
    # Only the final searched turn may have returned to the original forecast.
    bad_exit = (
        (C("first") != before + 1)
        | (C("last") != before + after)
        | (C("distinct") != after)
        | (C("outstanding") & (C("last") != C("live")))
        | (C("duration") + (~C("outstanding")).cast(pl.UInt32) != after)
    )
    if f.filter(invalid | (needs_exit & bad_exit)).height:
        raise ValueError("Incomplete or noncontiguous game history")
    return f


def per_position(delta, lengths, cluster):
    """Ratio of paired totals to live turns, with a linearized interval."""
    mean = delta.sum() / lengths.sum()
    return paired(mean + (delta - mean * lengths) / lengths.mean(), cluster)


def measure(f, factor):
    cluster = groups(f)
    before = f["opening"].to_numpy()
    after = factor * f["after"].to_numpy()
    total = before + after
    lengths = f["live"].to_numpy()
    brier = f["opening_brier"].to_numpy() + factor * f["after_brier"].to_numpy()
    return dict(
        games=len(f),
        turns=int(lengths.sum()),
        opening=paired(before, cluster),
        after=paired(after, cluster),
        total=paired(total, cluster),
        per_position=per_position(total, lengths, cluster),
        equal_game=paired(total / lengths, cluster),
        brier_per_position=per_position(brier, lengths, cluster),
        windows_better=int((np.bincount(cluster[1], total) < 0).sum()),
        windows=f["window"].n_unique(),
    )


def influence(f, factor):
    changes = f["opening"].to_numpy() + factor * f["after"].to_numpy()
    return leave_one_out(f, changes)


def leave_one_out(f, changes):
    cluster = groups(f)

    def omit(ids, values):
        leave = (changes.sum() - np.bincount(ids, values)) / (len(f) - np.bincount(ids))
        return [float(leave.min()), float(leave.max())]

    return dict(
        omit_game=omit(cluster[0], changes),
        omit_window=omit(cluster[1], changes),
        omit_player=omit(cluster[2], np.tile(changes, 2)),
    )


def score_distance(full, active, extra, name):
    """How far the practical score moves away from v6.1 on a 100-point scale."""
    opening = active.join(full.select(*GAME), on=GAME, how="semi")
    points = 100 * np.concatenate(
        [abs(opening[name] - opening["p"]), abs(extra["gradual"] - extra["p"])]
    )
    return dict(
        changed=int((points > 1e-10).sum()),
        at_least_one=int((points >= 1 - 1e-10).sum()),
        mean_abs=float(points.sum() / full["live"].sum()),
        max_abs=float(points.max()),
    )


def result(source, active, extra, choice):
    name = choice["name"]
    f = account(source, active, extra, name)
    full = f.filter(C("complete"))
    exits = full.filter(C("after_count") > 0)
    rating = (C("wr") + C("br")) / 2
    lengths = {
        "under_40": C("live") < 40,
        "40_to_79": C("live").is_between(40, 79),
        "80_plus": C("live") >= 80,
    }
    splits = {
        "review_white": C("reviewed_white"),
        "review_black": ~C("reviewed_white"),
        "below_1400": rating < 1400,
        "1400_to_1799": (rating >= 1400) & (rating < 1800),
        "1800_plus": rating >= 1800,
        **lengths,
        "timeout": C("timeout"),
        "normal": ~C("timeout"),
    }
    primary = measure(f, RATE)
    direct = measure(full, 1)
    first = extra.filter(C("n") == C("n").min().over(GAME)).with_columns(
        abrupt_step=C("p") - (1 - C("adjusted"))
    )
    phases = dict(
        opening=swings(active, ["p", name]),
        first_exit=swings(first, ["p", "abrupt", "gradual"]),
        return_path=swings(extra, ["p", "gradual"]),
    )
    stable = all(
        row["new"] == row["amplified"] == row["reversed"] == 0
        for row in (phases["opening"]["scores"][name], phases["return_path"]["scores"]["gradual"])
    )
    return dict(
        protocol=digest(PROTOCOL),
        selection=digest(CHOICE),
        coverage=dict(
            games_with_opening=f.filter(C("opening_count") > 0).height,
            sampled_with_opening=full.filter(C("opening_count") > 0).height,
            sampled_opening_turns=full["opening_count"].sum(),
            sampled_exit_turns=len(extra),
            sampled_zero_tail=int(full["live"].sum() - full["opening_count"].sum() - len(extra)),
            reached_exit=len(exits),
            changed_after_exit=exits.filter(C("duration") > 0).height,
            still_active_at_end=exits["outstanding"].sum(),
            duration_median=exits["duration"].median(),
            duration_p95=exits["duration"].quantile(0.95),
            duration_max=exits["duration"].max(),
            last_exit_ply=exits["last"].max(),
        ),
        score_distance=score_distance(full, active, extra, name),
        primary=primary,
        direct=direct,
        influence=dict(primary=influence(f, RATE), direct=influence(full, 1)),
        diagnostics={k: measure(full.filter(v), 1) for k, v in splits.items()},
        primary_by_length={k: measure(f.filter(v), RATE) for k, v in lengths.items()},
        steps=phases,
        audit=audit(source, active, extra, choice),
        passed=bool(primary["total"][2] < 0 and direct["total"][0] < 0 and stable),
    )


def score(choice):
    check_games("complete")
    source = sources("complete")
    check_sample(source)
    active = scored(positions("complete"), choice["model"], [choice["name"]])
    check_prefixes(source, active, json.loads(BOOK.read_text())["lines"])
    extra = pl.read_parquet(TRAILS)
    report = result(source, active, extra, choice)
    write_report(REPORT, report)
    for key in ("coverage", "primary", "direct", "audit", "passed"):
        print(key, report[key], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("search", "score"))
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 11))
    args = parser.parse_args()
    choice = candidate()
    if args.stage == "search":
        search_games(choice, args.workers)
    else:
        score(choice)
