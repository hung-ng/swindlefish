"""Compare exact winning choices, clock pressure and distance to mate on later games."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import chess
import chess.syzygy
import numpy as np
import polars as pl
from next_endgame import ENGINE, TABLES, TEST, TRAIN, cache_path, sha, windows
from sample_v6 import key, read
from scipy.special import expit, logit
from validate_v5 import losses, tree4
from validate_v6 import align

from swindlefish.data.extract import parse_headers
from swindlefish.winprob.v5 import enrich
from swindlefish.winprob.v6 import regularized
from swindlefish.winprob.v61 import bounded, logits

MODEL = Path("app/src/model/modelV61.json")
REPORT = Path("docs/next-endgame.json")


def tactical_moves(fen, tables):
    """Count legal checks, captures or promotions once each, then count those that win."""
    board = chess.Board(fen)
    candidates = wins = 0
    for move in board.legal_moves:
        if move.promotion or board.is_capture(move) or board.gives_check(move):
            candidates += 1
            board.push(move)
            wins += tables.probe_wdl(board) < 0
            board.pop()
    return candidates, wins


def load():
    stats = {"fit": Counter(), "test": Counter()}
    extraction = sha(Path(__file__).with_name("next_endgame.py"))
    binary = sha(ENGINE)
    frames, players = [], {}
    for month, path in windows():
        out = cache_path(path)
        meta = json.loads(out.with_suffix(".json").read_text())
        if meta["inputs"] != dict(archive=sha(path), engine=binary, extraction=extraction):
            raise ValueError(f"Stale inputs for {out}")
        if meta["rows"] != sha(out):
            raise ValueError(f"Changed cache {out}")
        stats["fit" if month in TRAIN else "test"].update(meta["stats"])
        frame = pl.read_parquet(out)
        sites = set(frame["site"])
        for text in read(path):
            head, _, body = text.partition("\n\n")
            if body.count("x") < 27:
                continue
            h = parse_headers(head)
            site = h["Site"]
            if site in sites:
                if site in players or h["UTCDate"][:7].replace(".", "-") != month:
                    raise ValueError("Unexpected month or repeated game")
                players[site] = tuple(key(h[color].lower()) for color in ("White", "Black"))
        frames.append(frame.with_columns(pl.lit(month).alias("month")))
    data = align(enrich(pl.concat(frames, how="vertical_relaxed")))
    with chess.syzygy.open_tablebase(TABLES, load_dtz=False) as tables:
        tactical, winning = zip(*(tactical_moves(fen, tables) for fen in data["fen"]), strict=True)
    data = data.with_columns(
        pl.Series("tactical", tactical), pl.Series("winning_tactical", winning)
    )
    if (data["winning_tactical"] > data["wins"]).any():
        raise ValueError("Inconsistent win counts")
    return data, players, stats


def design(f):
    """Only information available before the played move may enter a forecast."""
    material = [
        f"{who}_{kind}"
        for who in ("stm", "opp")
        for kind in ("pawns", "knights", "bishops", "rooks", "queens")
    ]
    time = f.select("stm_clock", "opp_clock", "base_seconds", "increment").to_numpy()
    context = np.column_stack(
        [
            np.log1p(time),
            time[:, :2] < 3,
            time[:, 3] > 0,
            f.select(
                "stm_rating", "opp_rating", "in_check", "stm_legal_moves", "tactical", *material
            )
            .to_numpy()
            .astype(float),
        ]
    )
    counts = f.select("wins", "draws", "losses").to_numpy()
    choices = np.column_stack(
        [np.log1p(counts), counts[:, 0] / counts.sum(axis=1), counts[:, 0] == 1]
    )
    n = f["winning_tactical"].to_numpy()
    total = f["tactical"].to_numpy()
    kind = np.c_[np.log1p(n), n / counts[:, 0], n / np.maximum(1, total), n > 0]
    return context, choices, kind


def fit(x, y, train):
    mean = x[train].mean(axis=0)
    scale = x[train].std(axis=0)
    z = np.column_stack([(x - mean) / np.where(scale > 0, scale, 1), np.ones(len(x))])
    weights = regularized(z[train], y[train], np.zeros(z.shape[1]), None, penalty=2)
    return expit(z[~train] @ weights)


def paired(y, predictions, comparisons):
    """Each test game supplies one row. Resample the same indices for both forecasts."""
    per_game = {name: losses(y, p) for name, p in predictions.items()}
    differences = np.array([per_game[b] - per_game[a] for a, b in comparisons])
    rng = np.random.default_rng(4261)
    bootstrap = []
    for _ in range(50):
        idx = rng.integers(len(y), size=(40, len(y)))
        bootstrap.append(differences[:, idx].mean(axis=2))
    intervals = np.quantile(np.concatenate(bootstrap, axis=1), [0.025, 0.975], axis=1)
    return {
        "log_loss": {name: float(v.mean()) for name, v in per_game.items()},
        "change": {
            f"{b} - {a}": [float(differences[i].mean()), *intervals[:, i].tolist()]
            for i, (a, b) in enumerate(comparisons)
        },
    }


def forecasts(f, *, small=False):
    context, counts, kind = design(f)
    train = f["month"].is_in(TRAIN).to_numpy()
    designs = {
        "context": context,
        "counts": counts,
        "both": np.c_[context, counts],
    }
    comparisons = [("context", "both"), ("counts", "both")]
    if not small:
        designs["with_kind"] = np.c_[context, counts, kind]
        comparisons.append(("both", "with_kind"))
    if small:
        dtm = f["dtm"].to_numpy()
        exact = np.c_[np.log(dtm), dtm == 1]
        announced = np.c_[f["mate_sign"].to_numpy(), np.log1p(np.nan_to_num(f["mate_moves"]))]
        designs.update(
            counts_dtm=np.c_[counts, exact],
            both_engine=np.c_[context, counts, announced],
            both_engine_dtm=np.c_[context, counts, announced, exact],
        )
        comparisons += [
            ("counts", "counts_dtm"),
            ("both", "both_engine"),
            ("both_engine", "both_engine_dtm"),
        ]
    result = {}
    for target, values in (
        ("preserve", f["after"] > 0),
        ("win_game", f["result"] == 1),
        ("points", f["result"]),
    ):
        y = values.to_numpy().astype(float)
        predictions = {k: fit(x, y, train) for k, x in designs.items()}
        result[target] = paired(y[~train], predictions, comparisons)
    return result


def incremental(f, base, p, train):
    """Compare counts to a matched fit that also knows this is a tablebase win."""
    context, counts, kind = design(f)
    score = logit(np.clip(p, 1e-6, 1 - 1e-6))
    y = f["result"].to_numpy().astype(float)
    predictions = {base: p[~train]}
    for name, x in (
        ("recalibrated", score[:, None]),
        ("with_context", np.c_[score, context]),
        ("with_counts", np.c_[score, context, counts]),
        ("with_kind", np.c_[score, context, counts, kind]),
    ):
        q = fit(x, y, train)
        predictions[name] = np.maximum(q, np.where(f["can_lose"].to_numpy()[~train], 0.0, 0.5))
    return paired(
        y[~train],
        predictions,
        [
            (base, "recalibrated"),
            (base, "with_counts"),
            ("with_context", "with_counts"),
            ("with_counts", "with_kind"),
        ],
    )


def summary(f):
    return {
        "games": len(f),
        "gave_up_win": int((f["after"] <= 0).sum()),
        "to_loss": int((f["after"] < 0).sum()),
        "won": int((f["result"] == 1).sum()),
        "drawn": int((f["result"] == 0.5).sum()),
        "time_forfeit": int(f["time_forfeit"].sum()),
    }


def groups(f, small):
    result = {"overall": summary(f)}
    if small:
        categories = {"dtm_plies": ("dtm", [2, 10, 20])}
    else:
        categories = {
            "seconds": ("stm_clock", [3, 10, 60]),
            "rating": ("stm_rating", [1200, 1600, 2000]),
            "winning_moves": ("wins", [2, 5]),
            "pieces": ("pieces", [4, 5]),
            "increment": ("increment", [1]),
            "after": ("after", [0, 1]),
        }
    for key_name, (name, edges) in categories.items():
        bucket = np.digitize(f[name].to_numpy(), edges)
        labels = [
            f"below_{edges[0]}",
            *(f"{left}_to_{right - 1}" for left, right in zip(edges[:-1], edges[1:], strict=True)),
            f"{edges[-1]}_plus",
        ]
        if key_name == "after":
            labels = ["loss", "draw", "win"]
        result[key_name] = {name: summary(f.filter(bucket == i)) for i, name in enumerate(labels)}
    if not small:
        only = f["wins"] == 1
        for label, mask in (
            ("only_tactical", only & (f["winning_tactical"] == 1)),
            ("only_quiet", only & (f["winning_tactical"] == 0)),
            ("multiple", ~only),
        ):
            result[label] = summary(f.filter(mask))
            result[label + "_under10"] = summary(f.filter(mask & (f["stm_clock"] < 10)))
            result[label + "_10plus"] = summary(f.filter(mask & (f["stm_clock"] >= 10)))
    return result


def study(f, players, *, small=False):
    if f["site"].n_unique() != len(f):
        raise ValueError("Duplicate game inside cohort")
    train = f["month"].is_in(TRAIN)
    test = f.filter(~train)
    seen = {who for game in f.filter(train)["site"] for who in players[game]}
    fresh = sum(seen.isdisjoint(players[game]) for game in test["site"])
    report = {
        "fit": summary(f.filter(train)),
        "test": groups(test, small),
        "both_unseen": fresh,
        "cursed_or_blessed": int(f["cursed"].sum()),
        "max_halfmoves": int(f["halfmoves"].max()),
        "forecasts": forecasts(f, small=small),
    }
    if small:
        report["engine_announced_mate"] = int((test["mate_sign"] > 0).sum())
    else:
        report["v4"] = incremental(f, "v4", tree4(f), train.to_numpy())
        model = json.loads(MODEL.read_text())
        report["v61_november"] = incremental(
            test, "v61", bounded(test, logits(model, test)), (test["month"] != TEST[-1]).to_numpy()
        )
        report["months"] = {m: summary(test.filter(pl.col("month") == m)) for m in TEST}
    return report


def main():
    frame, players, stats = load()
    report = {
        "windows": stats,
        "inputs": {
            str(p): sha(p)
            for p in (
                ENGINE,
                MODEL,
                MODEL.with_name("modelV4.json"),
                Path("data/v34_report.json"),
            )
        },
        "three_to_five": study(frame.filter(pl.col("first")), players),
        "three_to_four": study(frame.filter(pl.col("pieces") <= 4), players, small=True),
    }
    REPORT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
