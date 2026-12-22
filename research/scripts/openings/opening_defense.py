"""Estimate human defense errors, then test their value for the live forecast."""

import json
from pathlib import Path

import chess
import numpy as np
import polars as pl
from compact_reports import write_report
from opening_continuity import CHOICE, limit_updates, positions, scored
from opening_fit import offsets
from opening_followup import sources
from opening_games import candidate
from opening_replay import GAME, TRAJECTORIES, check_games
from opening_search import BOOK
from opening_short import mate_available
from scipy.special import expit, logit
from score_replay_v62 import digest

from swindlefish.winprob.v6 import regularized

C = pl.col
PLAN = Path("docs/opening-tactics-protocol.md")
FIT = TRAJECTORIES / "defense.json"
REFERENCE = ("november", "confirm", "holdout", "return")
RISKS = ("mate", "costly")
FITS = ("tactical", "adaptive", "equal", "joint")


def defense_profile(fen, scores):
    """Use the same cached twenty-line analysis regardless of the review side."""
    board = chess.Board(fen)
    if mate_available(board):
        raise ValueError("Expected no forced mate in one inside the opening list")
    centipawns = {move: cp for move, cp, _ in scores}
    best, worst = max(centipawns.values()), min(centipawns.values())
    legal = list(board.legal_moves)
    if len(scores) != min(20, len(legal)):
        raise ValueError("Incomplete search")
    # Outside the top twenty we only know the bound set by the last scored move.
    test_cost = best - worst >= 100
    mate, costly = [], []
    for move in legal:
        san = board.san(move)
        if test_cost and best - centipawns.get(move.uci(), worst) >= 100:
            costly.append(san)
        board.push(move)
        if mate_available(board):
            mate.append(san)
        board.pop()
    square = chess.F2 if board.turn else chess.F7
    return dict(
        mate=sorted(mate),
        costly=sorted(costly),
        gap=min(best - scores[1][1], 250) / 100 if len(scores) > 1 else 2.5,
        safe=sum(best - cp < 50 for cp in centipawns.values()) / 20,
        replies=len(legal),
        attackers=len(board.attackers(not board.turn, square)),
    )


def profiles(book):
    return {
        line: defense_profile(data["fen"], book["scores"][data["fen"]][1])
        for line, data in book["lines"].items()
        if len(line.split()) <= 6
    }


def defender_band(n):
    rating = pl.when(n % 2 == 1).then(C("br")).otherwise(C("wr"))
    return (rating >= 1400).cast(pl.Int8) + (rating >= 1800).cast(pl.Int8)


def replies(source, field):
    """The reply is a label. The predictor sees only the prefix and defender band."""
    moves = source.with_columns(moves=C(field).str.split(" "))
    return pl.concat(
        [
            moves.filter(C("moves").list.len() > n).select(
                *GAME,
                "window",
                opening=C("moves").list.head(n).list.join(" "),
                band=defender_band(pl.lit(n)),
                reply=C("moves").list.get(n),
            )
            for n in range(1, 7)
        ]
    )


def rates(lines):
    counts = []
    for sample in REFERENCE:
        rows = replies(sources(sample), "line")
        counts.append(rows.group_by("opening", "band", "reply").len())
    stats = {line: np.zeros((3, 3), dtype=int) for line in lines}
    for line, band, reply, count in pl.concat(counts).iter_rows():
        if line in lines:
            stats[line][band] += count * np.array([1, *(reply in lines[line][k] for k in RISKS)])
    result = {}
    for j, kind in enumerate(RISKS, 1):
        eligible = [values for line, values in stats.items() if lines[line][kind]]
        totals = np.sum(eligible, axis=(0, 1))
        pooled = float(totals[j] / totals[0])
        result[kind] = dict(events=int(totals[j]), observations=int(totals[0]), pooled=pooled)
        for line, values in stats.items():
            if not lines[line][kind]:
                continue
            prior = (values[:, j].sum() + 20 * pooled) / (values[:, 0].sum() + 20)
            estimates = (values[:, j] + 40 * prior) / (values[:, 0] + 40)
            lines[line][kind + "_rate"] = [float(prior), *estimates.tolist()]
    return result


def lookup(lines):
    rows = []
    for line, info in lines.items():
        for band in range(3):
            row = dict(opening=line, band=band)
            for k in RISKS:
                prior, *by_rating = info.get(k + "_rate", [0.0] * 4)
                row[k + "_prior"] = prior
                row[k + "_risk"] = by_rating[band]
                row[k + "_possible"] = bool(info[k])
            rows.append({**row, **{k: info[k] for k in ("gap", "safe", "replies", "attackers")}})
    return pl.DataFrame(rows).with_columns(C("band").cast(pl.Int8))


def panel(sample, lines, base):
    source = sources(sample)
    pos = positions(sample)
    clock = pl.concat_list(*[f"c{j}" for j in range(1, 7)])
    meta = source.select(*GAME, "live", "wr", "br", clocks=clock)
    f = (
        pos.join(meta, on=GAME, how="left", maintain_order="left", validate="m:1")
        .with_columns(band=defender_band(C("n")))
        .join(
            lookup(lines), on=["opening", "band"], how="left", maintain_order="left", validate="m:1"
        )
    )
    if f["live"].null_count() or f.filter((C("n") > 0) & C("replies").is_null()).height:
        raise ValueError("Incomplete features")
    n = C("n")
    spent = C("clocks").list.get(n - 3) - C("clocks").list.get(n - 1)
    f = f.with_columns(spent=pl.when(n >= 3).then(spent).otherwise(0)).drop("clocks")
    # No correction is applied on the starting board.
    f = f.fill_null(0).with_columns(C(k + "_possible").fill_null(False) for k in RISKS)
    scale = np.where(np.isin(f["n"].to_numpy(), [4, 5]), 0.75, 0.5)
    return f.with_columns(
        shift=pl.Series(scale * offsets(f, base, "shared")),
        common=pl.Series(scale * offsets(f, base, "overall")),
    )


def design(f):
    """Both feature blocks describe the last mover facing a human response."""

    def col(k):
        return f[k].to_numpy().astype(float)

    tactical = {}
    for k in RISKS:
        tactical[k] = col(k + "_possible")
        tactical[k + "_prior"] = col(k + "_prior") * 5
        tactical[k + "_skill"] = (col(k + "_risk") - col(k + "_prior")) * 10

    side = np.where(col("n") % 2 == 1, 1.0, -1.0)
    level = (col("wr") + col("br") - 3200) / 800
    gap = (col("wr") - col("br")) * side / 300
    pace = np.log1p(col("spent").clip(0, 20))
    common = col("common") * 20
    difficulty = {
        "margin": col("gap"),
        "safe": col("safe"),
        "choices": (col("replies") - 30) / 15,
        "pressure": col("attackers"),
    }
    adaptive = dict(
        intercept=np.ones(len(f)),
        side=side,
        level=level,
        gap=gap,
        favorite=abs(gap),
        pace=pace,
        common=common,
        level_common=level * common,
        gap_common=gap * common,
        **difficulty,
        **{k + "_level": a * level for k, a in difficulty.items()},
    )
    return tactical, adaptive


def inputs():
    return dict(plan=digest(PLAN), candidate=digest(CHOICE), features=digest(Path(__file__)))


def train():
    choice = candidate()
    check_games("short")
    lines = profiles(json.loads(BOOK.read_text()))
    references = rates(lines)
    print("Reply frequencies", references, flush=True)
    f = pl.concat(
        [panel(s, lines, choice["model"]).filter(C("n") > 0) for s in ("complete", "short")]
    )
    tactical, adaptive = design(f)
    prior = logit(f["p"].to_numpy()) + f["shift"].to_numpy()
    weights = 1 / f["live"].to_numpy()
    weights /= weights.mean()
    fits = {}
    for key in FITS:
        block = (
            tactical
            if key == "tactical"
            else {**adaptive, **tactical}
            if key == "joint"
            else adaptive
        )
        x = np.column_stack([prior, *block.values()])
        coefficients = regularized(
            x,
            f["y"].to_numpy(),
            [1.0] + [0.0] * len(block),
            [(1.0, 1.0)] + [(-0.5, 0.5)] * len(block),
            penalty=300,
            weights=weights if key == "equal" else None,
        )
        fits[key] = dict(zip(block, coefficients[1:], strict=True))
        print(key, "fit on", len(f), "opening positions", flush=True)
    write_report(
        FIT, dict(inputs=inputs(), references=references, lines=lines, fits=fits, turns=len(f))
    )


def forecast(f, model, base):
    """Bound all variants independently, starting on the same pregame score."""
    tactical, adaptive = design(f)
    features = {**adaptive, **tactical}
    p, n = f["p"].to_numpy(), f["n"].to_numpy()
    z = logit(p) + f["shift"].to_numpy()
    out = scored(f, base, ["early_bounded"])
    cols = {}
    for k, coefficients in model["fits"].items():
        delta = sum(features[j] * coef for j, coef in coefficients.items())
        target = np.clip(expit(z + delta), p - 0.02, p + 0.02)
        values = limit_updates(p, target, n, 1, 6)
        cols[k] = pl.Series(values[n > 0])
        steps = values[1:] + values[:-1] - 1
        cols[k + "_step"] = pl.Series(steps[n[1:] > 0])
    return out.with_columns(**cols)


if __name__ == "__main__":
    train()
