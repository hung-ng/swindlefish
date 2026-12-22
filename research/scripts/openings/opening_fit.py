"""Calibrate live opening scores using only prior games and October outcomes."""

import json

import numpy as np
import polars as pl
from opening_sample import paths
from opening_search import REFERENCE, START
from scipy.special import expit, logit

from swindlefish.opening_selection import BOOK, ROOT
from swindlefish.winprob.v6 import regularized

C = pl.col
STUDY = C("n").is_between(3, 6)
BLITZ = (C("base") == 180) & (C("inc") == 0)


def load(sample, root=ROOT):
    start = START[sample]
    files = [root / sample / p.name for p in paths(sample)[start:]]
    f = pl.read_parquet(files)
    white = C("n") % 2 == 1
    # The probability, rating gap and result always describe the last mover.
    return f.with_columns(
        y=(1 + pl.when(white).then(C("result")).otherwise(-C("result"))) / 2,
        mover=pl.when(white).then(C("white")).otherwise(C("black")),
        opponent=pl.when(white).then(C("black")).otherwise(C("white")),
        gap=(C("wr") - C("br")) * pl.when(white).then(1).otherwise(-1),
        level=(C("wr") + C("br")) / 2,
        wide=C("reviewed_white") != white,
    )


def prior_counts(f, prior):
    """Player exposure includes the same line in the same color in any prior control."""
    source = prior.select("white", "black", C("line").str.split(" ").alias("moves"))
    panels = []
    for n in range(3, 7):
        group = f.filter(C("n") == n)
        if group.is_empty():
            continue
        past = source.filter(C("moves").list.len() >= n).with_columns(
            opening=C("moves").list.head(n).list.join(" ")
        )
        for role, color in zip(
            ("mover", "opponent"), ("white", "black") if n % 2 else ("black", "white"), strict=True
        ):
            seen = source.group_by(color).len(role + "_games").rename({color: role})
            played = past.group_by(color, "opening").len(role + "_line").rename({color: role})
            group = (
                group.join(seen, on=role, how="left", maintain_order="left")
                .join(played, on=[role, "opening"], how="left", maintain_order="left")
                .with_columns(C(role + "_games").fill_null(0), C(role + "_line").fill_null(0))
            )
        panels.append(group)
    return pl.concat(panels)


def panel(f):
    lines = json.loads(BOOK.read_text())["lines"]
    fields = pl.DataFrame(
        [(k, v["group"], v["count"], v["parent"]) for k, v in lines.items()],
        schema=["opening", "group", "count", "parent"],
        orient="row",
    )
    prior = pl.read_parquet(paths("october")[:REFERENCE], columns=["white", "black", "line"])
    rows = prior_counts(f.filter(STUDY), prior).join(fields, on="opening", maintain_order="left")
    if len(rows) != len(f.filter(STUDY)):
        raise ValueError("Unknown opening in replay")
    return rows.with_columns(
        cell=pl.concat_str("n", "wide", separator="/"),
        line=pl.concat_str("opening", "wide", separator="/"),
    )


def shifts(z, y, groups, penalty):
    """Independent intercepts with a fixed logit offset and Gaussian shrinkage."""
    names, index = np.unique(groups, return_inverse=True)
    shift = np.zeros(len(names))
    for _ in range(30):
        p = expit(z + shift[index])
        grad = np.bincount(index, p - y) + penalty * shift
        hess = np.bincount(index, p * (1 - p)) + penalty
        update = np.clip(shift - grad / hess, -1.5, 1.5)
        if np.max(np.abs(update - shift)) < 1e-9:
            return dict(zip(names.tolist(), update.tolist(), strict=True))
        shift = update
    raise ValueError("Opening intercepts did not converge")


def lookup(f, name, params):
    return f[name].replace_strict(params, default=0.0, return_dtype=pl.Float64).to_numpy()


def offsets(f, model, name):
    overall = lookup(f, "cell", model["overall"])
    if name == "overall":
        return overall
    level = "opening" if name == "shared" else "line"
    return np.clip(overall + lookup(f, level, model[name]), -1.5, 1.5)


def features(f):
    """Nested controls separate fast play, move frequency and observed experience."""

    def value(name):
        return f[name].to_numpy().astype(float)

    t = value("spent")
    pace = np.log1p(np.minimum(t, 20)) - np.log(2)
    level = (value("level") - 1600) / 400
    gap = value("gap") / 400
    ply = value("n")
    common = np.log((value("count") + 0.5) / (value("parent") + 1))
    reach = np.log1p(value("parent")) - 8
    activity = [np.log1p(value(who + "_games")) for who in ("mover", "opponent")]
    history = [np.log1p(value(who + "_line")) for who in ("mover", "opponent")]
    return {
        "pace": [
            np.ones(len(f)),
            level,
            gap,
            pace,
            t == 0,
            t <= 1,
            pace * level,
            pace * gap,
            *(pace * (ply == i) for i in (4, 5, 6)),
        ],
        "popularity": [common, reach],
        "popularity_time": [common * pace, reach * pace],
        "activity": [*activity, *(a * pace for a in activity)],
        "experience": history,
        "experience_time": [h * pace for h in history],
    }


def fit(f):
    y = f["y"].to_numpy()
    z = logit(f["p"].to_numpy())
    model = {"overall": shifts(z, y, f["cell"].to_numpy(), 0)}
    base = z + offsets(f, model, "overall")
    for name, level, penalty in (
        ("unpooled", "line", 0),
        ("pooled", "line", 50),
        ("shared", "opening", 50),
    ):
        model[name] = shifts(base, y, f[level].to_numpy(), penalty)
    x = [z + offsets(f, model, "pooled")]
    model["extra"] = {}
    for name, terms in features(f).items():
        x.extend(terms)
        model["extra"][name] = regularized(
            np.column_stack(x),
            y,
            [1] + [0] * (len(x) - 1),
            [(1, 1)] + [(-1, 1)] * (len(x) - 1),
            penalty=25,
        )
    model["clock"] = {
        n: (1 + np.bincount(f.filter(C("n") == n)["spent"].to_numpy(), minlength=12)[:12]).tolist()
        for n in range(3, 7)
    }
    return model


def taper(p, shift, plies):
    scale = np.where(np.isin(plies, [3, 6]), 0.5, 0.75)
    updated = expit(logit(p) + shift * scale)
    return np.clip(updated, p - 0.02, p + 0.02)


def predict(f, model):
    p = f["p"].to_numpy()
    z = logit(p)
    forecasts = {"average": f["average"].to_numpy(), "smooth": f["smooth"].to_numpy()}
    for name in ("overall", "unpooled", "pooled", "shared"):
        forecasts[name] = expit(z + offsets(f, model, name))
    shift = offsets(f, model, "pooled")
    forecasts["half"] = expit(z + shift / 2)
    forecasts["combined"] = expit(logit(forecasts["smooth"]) + shift)
    if "isotonic" in f.columns:
        forecasts["isotonic"] = f["isotonic"].to_numpy()
        plies = f["n"].to_numpy()
        adjustment = offsets(f, model, "shared")
        forecasts["taper"] = taper(p, adjustment, plies)
        forecasts["joint"] = taper(forecasts["isotonic"], adjustment, plies)
        forecasts["taper_overall"] = taper(p, offsets(f, model, "overall"), plies)
    x = [z + shift]
    for name, terms in features(f).items():
        x.extend(terms)
        forecasts[name] = expit(np.column_stack(x) @ model["extra"][name])
    return forecasts


if __name__ == "__main__":
    train = panel(load("october"))
    model = fit(train)
    print(len(train), "turns,", len(model["shared"]), "lines")
    (ROOT / "fit.json").write_text(json.dumps(model, sort_keys=True))
