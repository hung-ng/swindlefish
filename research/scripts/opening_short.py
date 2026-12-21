"""Diagnose the opening correction on separate short games with verified endings."""

import argparse
import json
from pathlib import Path

import chess
import numpy as np
import polars as pl
from compact_reports import write_report
from opening_continuity import CHOICE, positions, prepare, scored
from opening_followup import follow_exits, loss_change, sources
from opening_games import (
    ONE_IN_EIGHT,
    account,
    audit,
    candidate,
    check_prefixes,
    check_sample,
    full_games,
    leave_one_out,
)
from opening_replay import GAME, TRAJECTORIES, check_games
from opening_sample import REPORTS
from opening_score import groups, paired
from opening_search import BOOK
from score_replay_v62 import digest
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from validate_v5 import losses

C = pl.col
PROTOCOL = Path("docs/opening-short-protocol.md")
REPORT = REPORTS / "opening-short.json"
TRAILS = TRAJECTORIES / "short-exits.parquet"
SHORT = C("live") < 40
EARLY = C("live") < 16
SELECTED = SHORT & (EARLY | ONE_IN_EIGHT)
MATE = C("mating_move").is_not_null()
QUEEN_MATE = C("mating_move").str.contains("^Qx?f[27]#?$").fill_null(False)


def openings(choice):
    source = sources("short")
    check_sample(source, SHORT)
    active = scored(positions("short"), choice["model"], [choice["name"]], control=True)
    check_prefixes(source, active, json.loads(BOOK.read_text())["lines"])
    return source, active


def search(choice, workers):
    prepare(["short"])
    source, active = openings(choice)
    short = full_games(source)
    selected = short.filter(SELECTED)
    print(len(source), "eligible,", len(short), "short,", len(selected), "followed", flush=True)
    extra = follow_exits(selected, active, choice["name"], workers=workers)
    extra.write_parquet(TRAILS)


def changes(f, *, direct=False):
    """Every opening is observed. Only later differences need sampling weights."""
    if direct:
        f = f.filter(ONE_IN_EIGHT)
    weight = pl.lit(1) if direct else pl.when(EARLY).then(1).otherwise(8)
    total = C("opening") + weight * C("after")
    return f.with_columns(
        total=total,
        change=total / C("live"),
        inside=C("opening") / C("live"),
        later=weight * C("after") / C("live"),
        squared=(C("opening_brier") + weight * C("after_brier")) / C("live"),
        actual=(1 + C("result")) / 2,
    )


def summary(f):
    cluster = groups(f)
    fields = ("change", "total", "inside", "later", "squared")
    return dict(
        games=len(f),
        selected=f["complete"].sum(),
        positions=f["live"].sum(),
        white=f["actual"].mean(),
        windows_worse=int((np.bincount(cluster[1], f["change"]) > 0).sum()),
        **{k: paired(f[k].to_numpy(), cluster) for k in fields},
    )


def slice_results(f, predicates):
    """Contributions add up for disjoint partitions, even with unequal group sizes."""
    out = {}
    for key, mask in predicates.items():
        part = f.filter(mask)
        out[key] = dict(
            games=len(part),
            white=part["actual"].mean(),
            change=paired(part["change"].to_numpy(), groups(part)),
            contribution=part["change"].sum() / len(f),
        )
    return out


def white_positions(active, source, name):
    """Undo the alternating last-mover perspective before comparing outcomes."""
    keep = ["live", "wr", "br", "result", "c3", "c4", "c5", "c6"]
    f = active.join(source.select(*GAME, *keep), on=GAME, validate="m:1")
    if len(f) != len(active):
        raise ValueError("Opening outside sample")
    white = C("n") % 2 == 1

    def score(key):
        return pl.when(white).then(C(key)).otherwise(1 - C(key))

    f = f.with_columns(
        loss_change(f, name),
        base=score("p"),
        corrected=score(name),
        actual=score("y"),
        general=loss_change(f, "overall"),
    )
    if f.filter(C("actual") != (1 + C("result")) / 2).height:
        raise ValueError("Outcome perspective mismatch")
    return f


def matched(f, width):
    """Substitute outcomes from longer games at comparable opening positions."""
    by = ["opening", "reviewed_white", "white_band", "black_band", "clocks"]
    g = f.with_columns(
        white_band=C("wr") // width,
        black_band=C("br") // width,
        clocks=pl.concat_list("c3", "c4", "c5", "c6").list.head((C("n") - 2).clip(0)),
    )
    controls = (
        g.filter(~SHORT)
        .group_by(by)
        .agg(count=pl.len(), outcome=C("actual").mean(), control_p=C("base").mean())
        .filter(C("count") >= 3)
    )
    short = g.filter(SHORT)
    sample = short.join(controls, on=by, validate="m:1")
    weight = 1 / sample["live"].to_numpy()
    y = sample["outcome"].to_numpy()
    delta = losses(y, sample["corrected"].to_numpy()) - losses(y, sample["base"].to_numpy())
    return dict(
        matched=len(sample),
        available=len(short),
        weight_share=float(weight.sum() / (1 / short["live"]).sum()),
        **{
            k: float(np.average(sample[k], weights=weight))
            for k in ("actual", "base", "corrected", "outcome", "control_p", "delta")
        },
        substituted=float(np.average(delta, weights=weight)),
    )


def both_attack(fen):
    board = chess.Board(fen)
    pieces = {board.piece_type_at(s) for s in board.attackers(chess.WHITE, chess.F7)}
    return {chess.BISHOP, chess.QUEEN} <= pieces


def mate_available(board):
    """Check legal replies without consulting the move actually played."""
    for move in board.legal_moves:
        if board.gives_check(move):
            board.push(move)
            mate = board.is_checkmate()
            board.pop()
            if mate:
                return True
    return False


def with_mate_flags(rows):
    """Replay each game in order through the specified live positions."""
    rows = rows.sort(*GAME, "n")
    previous = None
    opportunities = []
    for site, white, black, moves, n in rows.select(*GAME, "moves", "n").iter_rows():
        if previous != (site, white, black):
            board = chess.Board()
            previous = site, white, black
        if not board.ply() < n <= len(moves):
            raise ValueError("Invalid continuation move number")
        for san in moves[board.ply() : n]:
            board.push_san(san)
        opportunities.append(mate_available(board))
    return rows.drop("moves").with_columns(mate=pl.Series(opportunities))


def mate_timing(short, extra):
    """Separate loss before a mating move becomes available from loss at or after it."""
    book = json.loads(BOOK.read_text())["lines"]
    if any(
        mate_available(chess.Board(data["fen"]))
        for line, data in book.items()
        if len(line.split()) <= 6
    ):
        raise ValueError("A supported opening can already end in mate")
    observed = extra.join(
        short.select(*GAME, "moves", "live", "mating_move"), on=GAME, validate="m:1"
    )
    observed = with_mate_flags(observed)
    observed = observed.with_columns(loss_change(observed, "gradual")).with_columns(
        contribution=C("delta") * pl.when(EARLY).then(1).otherwise(8) / C("live") / len(short),
        reached=C("mate").cum_max().over(GAME),
    )
    now = observed.filter("mate")
    reached = observed.filter("reached")
    # Stored scores describe the last mover. The player with mate is the opponent.
    return dict(
        turns=len(now),
        changed=now["different"].sum(),
        base=1 - now["p"].mean(),
        corrected=1 - now["gradual"].mean(),
        actual=1 - now["y"].mean(),
        at_or_after=reached["contribution"].sum(),
        queen_at_or_after=reached.filter(QUEEN_MATE)["contribution"].sum(),
    )


def visible(f, book):
    """Evaluate moves using only the visible prefix. Keep games of every length."""
    attacks = [
        line for line, info in book.items() if len(line.split()) == 5 and both_attack(info["fen"])
    ]
    second = C("n") == 3
    third = C("n") == 5
    bishop = C("opening").str.ends_with(" Bc4")
    queen = C("opening").str.contains(" Q(h5|f3)$")
    tests = dict(
        bishop=second & bishop,
        queen=second & queen,
        other=second & ~(bishop | queen),
        both=third & C("opening").is_in(attacks),
        rest=third & ~C("opening").is_in(attacks),
    )
    out = {}
    for label, test in tests.items():
        part = f.filter(test)
        out[label] = dict(
            games=len(part),
            actual=part["actual"].mean(),
            base=part["base"].mean(),
            corrected=part["corrected"].mean(),
            loss=paired(part["delta"].to_numpy(), groups(part)),
        )
    return out


def opening_effects(f, roster):
    """Remove line effects while keeping the half-move and search width."""
    per_game = f.group_by(GAME).agg(C("delta").sum(), C("general").sum())
    games = (
        roster.select(*GAME, "window", "live")
        .with_row_index("game")
        .join(per_game, on=GAME, how="left", validate="1:1")
        .fill_null(0)
    )
    cluster = groups(games)
    full = (games["delta"] / games["live"]).to_numpy()
    general = (games["general"] / games["live"]).to_numpy()
    return dict(
        games=len(games),
        turns=len(f),
        base=f["base"].mean(),
        corrected=f["corrected"].mean(),
        actual=f["actual"].mean(),
        lower_white=(f["corrected"] < f["base"] - 1e-12).mean(),
        full=paired(full, cluster),
        general=paired(general, cluster),
        line_increment=paired(full - general, cluster),
        by_ply={
            str(n): part["delta"].sum() / len(games)
            for (n,), part in f.sort("n")
            .with_columns(C("delta") / C("live"))
            .group_by("n", maintain_order=True)
        },
    )


def sensitivity(f, source):
    omitted = leave_one_out(f, f["change"].to_numpy())
    lines = source.select(*GAME, pair=C("line").str.split(" ").list.head(2).list.join(" "))
    pairs = f.join(lines, on=GAME, validate="1:1").group_by("pair").agg(pl.len(), C("change").sum())
    rest = (f["change"].sum() - pairs["change"]) / (len(f) - pairs["len"])
    omitted["omit_first_two_plies"] = [rest.min(), rest.max()]
    return omitted


def risk_features(f):
    """Use only what was visible after White's second move."""
    for line, w, b, clock in f.select("opening", "wr", "br", "c3").iter_rows():
        yield dict(
            line=line,
            level=(w + b - 3200) / 600,
            gap=(w - b) / 100,
            abs_gap=abs(w - b) / 100,
            pace=np.log1p(180 - clock),
        )


def predicted_risk(rows):
    """Does a high predicted chance of a short game identify bad updates?"""
    previous = positions("complete").filter(C("n") == 3)
    train = previous.join(sources("complete").select(*GAME, "wr", "br", "c3", "live"), on=GAME)
    test = rows.filter(C("n") == 3)
    vectorizer = DictVectorizer()
    x = vectorizer.fit_transform(risk_features(train))
    model = LogisticRegression(C=0.2, max_iter=500).fit(x, train["live"] < 40)
    risk = model.predict_proba(vectorizer.transform(risk_features(test)))[:, 1]
    out = dict(train=len(train), test=len(test), auc=float(roc_auc_score(test["live"] < 40, risk)))
    lo, hi = np.quantile(risk, [0.1, 0.9])
    for key, mask in (("lowest", risk <= lo), ("highest", risk > hi)):
        part = test.filter(mask)
        out[key] = dict(
            games=len(part),
            short=(part["live"] < 40).mean(),
            loss=paired(part["delta"].to_numpy(), groups(part)),
        )
    return out


def diagnose(base, source, active, name):
    f = changes(base)
    rows = white_positions(active, source, name)
    rating = (C("wr") + C("br")) / 2
    splits = dict(
        early=EARLY,
        later=~EARLY,
        mate=MATE,
        early_mate=EARLY & MATE,
        early_other=EARLY & ~MATE,
        later_mate=~EARLY & MATE,
        later_other=~EARLY & ~MATE,
        without_mate=~MATE,
        time=C("timeout"),
        other=~C("timeout") & ~MATE,
        queen_mate=QUEEN_MATE,
        white_queen_mate=QUEEN_MATE & (C("result") == 1),
        black_queen_mate=QUEEN_MATE & (C("result") == -1),
        without_queen_mate=~QUEEN_MATE,
        white_last=C("live") % 2 == 0,
        black_last=C("live") % 2 == 1,
        review_white=C("reviewed_white"),
        review_black=~C("reviewed_white"),
        below_1400=rating < 1400,
        middle=(rating >= 1400) & (rating < 1800),
        above_1799=rating >= 1800,
    )
    book = json.loads(BOOK.read_text())["lines"]
    return dict(
        primary=summary(f),
        direct=summary(changes(base, direct=True)),
        splits=slice_results(f, splits),
        cutoffs=slice_results(f, {str(k): C("live") < k for k in (32, 36, 38, 39)}),
        lengths=slice_results(f, {str(k): C("live") == k for k in range(2, 40)}),
        sensitivity=sensitivity(f, source),
        opening={
            k: opening_effects(rows.filter(test), source.filter(test))
            for k, test in dict(short=SHORT, longer=~SHORT).items()
        },
        matched={str(width): matched(rows, width) for width in (50, 100)},
        visible=visible(rows, book),
        visible_below_1400=visible(rows.filter(rating < 1400), book),
        predicted_risk=predicted_risk(rows),
    )


def analyze(choice):
    check_games("short")
    source, active = openings(choice)
    short = full_games(source)
    extra = pl.read_parquet(TRAILS)
    # Only the sampled continuations belong in the post-opening comparison.
    roster = short.drop("moves", "clocks").with_columns(pgn=pl.when(SELECTED).then(C("pgn")))
    supported = active.join(roster.select(*GAME), on=GAME, how="semi")
    base = account(roster, supported, extra, choice["name"])
    checks = audit(
        roster,
        supported,
        extra,
        choice,
        folder=TRAJECTORIES / "short-review",
        plan=PROTOCOL,
    )
    report = diagnose(base, source, active, choice["name"])
    report["mate_timing"] = mate_timing(short, extra)
    report.update(protocol=digest(PROTOCOL), selection=digest(CHOICE), audit=checks)
    write_report(REPORT, report)
    print(report["primary"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("search", "score"))
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 11))
    args = parser.parse_args()
    if args.stage == "search":
        search(candidate(), args.workers)
    else:
        analyze(candidate())
