"""Compare fixed live forecasts without refitting them on the November panel."""

import json
import subprocess
from pathlib import Path

import numpy as np
import polars as pl
from compact_reports import write_report
from opening_fit import BLITZ, STUDY, load, offsets, panel, predict, taper
from opening_replay import GAME, valid_through
from opening_sample import REPORTS, ROOT, paths
from opening_search import BOOK, REFERENCE, START, standard
from score_replay_v62 import digest
from validate_v5 import losses

C = pl.col
CLOCK = ("p", "average", "smooth")
ALL = (
    *CLOCK,
    "overall",
    "unpooled",
    "pooled",
    "shared",
    "half",
    "combined",
    "pace",
    "popularity",
    "popularity_time",
    "activity",
    "experience",
    "experience_time",
)


def groups(f):
    def ids(x):
        return x.rank("dense").to_numpy().astype(int) - 1

    # Cluster rematches by unordered pair. The same player can appear in either color.
    a, b = f["white"], f["black"]
    pair = f.select(
        pl.when(C("white") < C("black"))
        .then(C("white") + C("black"))
        .otherwise(C("black") + C("white"))
    ).to_series()
    return ids(f["game"]), ids(f["window"]), ids(pl.concat([a, b])), ids(pair)


def paired(delta, cluster, by_game=False):
    game, window, player, pair = cluster
    weight = 1 / np.bincount(game)[game] if by_game else np.ones(len(delta))
    mean = np.average(delta, weights=weight)
    influence = weight * (delta - mean) / weight.sum()

    def variance(g, x=influence):
        totals = np.bincount(g, x)
        return float(totals @ totals) * len(totals) / max(1, len(totals) - 1)

    dyadic = variance(player, np.tile(influence, 2)) - variance(pair)
    margin = 1.96 * max(variance(game), variance(window), dyadic) ** 0.5
    return [float(x) for x in (mean, mean - margin, mean + margin)]


def compare(f, names=ALL, contrasts=()):
    if f.is_empty():
        raise ValueError("Missing comparison sample")
    g = groups(f)
    y = f["y"].to_numpy()
    p = {name: f[name].to_numpy() for name in names}
    if not all(np.all((v > 0) & (v < 1)) for v in p.values()):
        raise ValueError("Invalid forecast")
    loss = {name: losses(y, v) for name, v in p.items()}

    def change(a, b):
        delta = loss[a] - loss[b]
        return dict(
            loss=paired(delta, g),
            by_game=paired(delta, g, True),
            brier=float(np.mean((p[a] - y) ** 2 - (p[b] - y) ** 2)),
            windows=int((np.bincount(g[1], delta) < 0).sum()),
        )

    return dict(
        games=int(g[0].max() + 1),
        turns=len(f),
        windows=f["window"].n_unique(),
        base_loss=float(loss["p"].mean()),
        actual=float(y.mean()),
        bias={name: float(v.mean() - y.mean()) for name, v in p.items()},
        vs_base={name: change(name, "p") for name in names if name != "p"},
        contrasts={a + "_vs_" + b: change(a, b) for a, b in contrasts},
    )


def clock_steps(f):
    values = np.array(f["curve"].drop_nulls().to_list())
    result = {"positions": len(values)}
    for i, name in enumerate((*CLOCK, "isotonic") if "isotonic" in f.columns else CLOCK):
        steps = 100 * np.diff(values[:, :, i], axis=1)
        inside = steps[:, :12]
        result[name] = dict(
            increases=int(np.sum(inside > 1e-9)),
            max_step=float(abs(inside).max()),
            mean_bend=float(np.mean(abs(np.diff(inside, axis=1)))),
            p99_step=float(np.quantile(abs(inside), 0.99)),
            boundary=float(abs(steps[:, 12]).mean()),
        )
    return result


def transitions(raw, f):
    """Switch perspectives to measure each live score change for the last mover."""
    names = ["p", "pooled", "half", "combined", "smooth", "shared"]
    if "joint" in f.columns:
        names.extend(["taper", "isotonic", "joint"])
    cols = ["game", "n", "cost", *names]
    edges = raw.filter(BLITZ & C("n").is_in([2, 7])).select(
        "game", "n", "cost", *(C("p").alias(k) for k in names)
    )
    x = pl.concat([edges, f.select(cols)]).sort("game", "n")
    move = x["n"].to_numpy()
    keep = np.diff(x["game"].to_numpy()) == 0
    if not np.all(np.diff(move)[keep] == 1):
        raise ValueError("Missing intermediate turn")
    # A player just got the move. Their earlier score is one minus the prior mover's.
    jumps = {k: 100 * (x[k].to_numpy()[1:] + x[k].to_numpy()[:-1] - 1) for k in names}
    checked = x["cost"].to_numpy()[1:] <= 0.05
    out = {}
    for n in range(3, 8):
        at = keep & (move[1:] == n)
        out[str(n)] = dict(
            turns=int(at.sum()),
            checked_good=int(np.sum(at & checked)),
            swings={
                k: dict(
                    mean_abs=float(abs(v[at]).mean()),
                    over_five=int(np.sum(at & (abs(v) > 5))),
                    extra_crossings=int(np.sum(at & (abs(v) > 5) & (abs(jumps["p"]) <= 5))),
                    naive_errors=int(np.sum(at & checked & (v < -5))),
                )
                for k, v in jumps.items()
            },
        )
    return out


def boundaries(raw, f, exits):
    """Measure entry by line and the first exit, including uncommon continuations."""
    before = raw.filter(C("n") == 2).select("game", prior=C("p"))
    enter = f.filter(C("n") == 3).join(before, on="game", validate="1:1")
    threshold = 0.05

    def large(name, other):
        return (C(name) + C(other) - 1).abs() > threshold

    new = large("taper", "prior") & ~large("p", "prior")
    top = (
        enter.group_by("opening")
        .agg(
            pl.len().alias("turns"),
            new.sum().alias("added"),
            (new & (C("taper") + C("prior") < 1)).sum().alias("down"),
        )
        .sort(["added", "opening"], descending=[True, False])
        .head(5)
    )
    key = [*GAME, "n"]
    leave = exits.select(*GAME, C("n") - 1, after=C("p")).join(
        f.select(*key, "p", "shared", "taper", "joint"), on=key, validate="1:1"
    )
    if len(leave) != len(exits):
        raise ValueError("Exit without a scored predecessor")
    out = {"entry": top.to_dicts(), "exit": {}}
    for n in range(3, 7):
        prev = leave.filter(C("n") == n)
        out["exit"][str(n + 1)] = dict(
            turns=len(prev),
            swings={
                name: prev.select(
                    over_five=large(name, "after").sum(),
                    extra_crossings=(large(name, "after") & ~large("p", "after")).sum(),
                    mean_abs=100 * (C(name) + C("after") - 1).abs().mean(),
                ).row(0, named=True)
                for name in ("p", "shared", "taper", "joint")
            },
        )
    return out


def nf3_examples(model):
    examples = json.loads(
        subprocess.check_output(
            ["node", "bench/openings.mjs", "--test", "--confirm", "--example"], cwd="app"
        )
    )
    cell = pl.DataFrame({"opening": ["e4 e5 Nf3"], "cell": ["3/false"]})
    shift = offsets(cell, model, "shared")
    for example in examples:
        curve = np.asarray(example.pop("curve"))
        example["p"] = curve[:, 0].tolist()
        example["taper"] = taper(curve[:, 0], shift, 3).tolist()
        example["isotonic"] = curve[:, 3].tolist()
    return examples


def report(sample):
    model = json.loads((ROOT / "fit.json").read_text())
    raw = load(sample)
    f = panel(raw)
    forecasts = predict(f.drop("y", "result", *GAME, "mover", "opponent"), model)
    f = f.with_columns(**{k: pl.Series(v) for k, v in forecasts.items()})
    x = f.filter(BLITZ)
    source = pl.scan_parquet(paths(sample)[START[sample] :]).filter(standard())
    coverage = {str(n): source.select(valid_through(n).sum()).collect().item() for n in range(3, 8)}
    fit_games = (
        pl.scan_parquet(paths("october")[REFERENCE:])
        .filter(standard())
        .select("white", "black")
        .collect()
    )
    known = pl.concat([fit_games[k] for k in ("white", "black")]).unique().implode()
    unseen = ~C("mover").is_in(known) & ~C("opponent").is_in(known)
    october = pl.read_parquet(paths("october"), columns=["white", "black"])
    prior = pl.concat([october[k] for k in ("white", "black")]).unique().implode()
    history = [
        ("pace", "pooled"),
        ("popularity", "pace"),
        ("popularity_time", "popularity"),
        ("activity", "popularity_time"),
        ("experience", "activity"),
        ("experience_time", "experience"),
        ("experience_time", "activity"),
    ]
    comparisons = [
        ("pooled", "overall"),
        ("pooled", "unpooled"),
        ("combined", "pooled"),
        *history,
    ]
    additional = ()
    if sample == "confirm":
        additional = ("taper", "isotonic", "joint", "taper_overall")
        comparisons.extend([("joint", "taper"), ("taper", "shared"), ("taper", "taper_overall")])
    splits = {f"ply{n}": C("n") == n for n in range(3, 7)}
    splits.update(
        tail=C("group") == "tail",
        common=C("group") == "common",
        prefix=C("group") == "prefix",
        white=C("n") % 2 == 1,
        black=C("n") % 2 == 0,
        unseen=unseen,
        unseen_october=~C("mover").is_in(prior) & ~C("opponent").is_in(prior),
        familiar=C("mover_line") > 0,
        slow=C("spent").is_between(6, 10),
        nf3=C("opening") == "e4 e5 Nf3",
        slow_nf3=(C("opening") == "e4 e5 Nf3") & C("spent").is_between(6, 10),
        rare_reply=C("count") < 0.1 * C("parent"),
        frequent_reply=C("count") >= 0.4 * C("parent"),
    )
    detail = {
        k: compare(
            x.filter(condition), ("p", "pooled", "smooth", "combined", "shared", *additional)
        )
        for k, condition in splits.items()
    }
    extra = {
        f"{b}+{inc}": compare(batch, (*ALL, *additional), contrasts=history)
        for (b, inc), batch in f.filter(~BLITZ).group_by("base", "inc")
    }
    results = dict(
        engine=json.loads(BOOK.read_text())["engine"],
        weights=digest(Path("app/src/model/modelV61.json")),
        eligible=coverage,
        main=compare(x, (*ALL, *additional), contrasts=comparisons),
        splits=detail,
        transfer=dict(sorted(extra.items())),
        sweep=clock_steps(x),
        transitions=transitions(raw, x),
        grade_checks=x["cost"].count(),
    )
    if sample == "confirm":
        results["boundaries"] = boundaries(raw, x, pl.read_parquet(ROOT / "exits.parquet"))
        results["examples"] = nf3_examples(model)
    write_report(ROOT / f"{sample}-results.json", results)
    print(len(x), "positions in", results["main"]["games"], "games")
    for name, m in results["main"]["vs_base"].items():
        print(name, np.round(np.array(m["loss"]) * 1e6, 2), m["windows"])
    return results


def published(results):
    """Keep the full primary comparisons and only the paired loss intervals by slice."""

    def summarize(batch):
        summary = dict(
            turns=batch["turns"],
            games=batch["games"],
            loss={k: v["loss"] for k, v in batch["vs_base"].items()},
        )
        if batch["contrasts"]:
            summary["contrasts"] = {k: v["loss"] for k, v in batch["contrasts"].items()}
        return summary

    out = results.copy()
    for field in ("splits", "transfer"):
        out[field] = {k: summarize(v) for k, v in results[field].items()}
    return out


if __name__ == "__main__":
    train = load("october").filter(STUDY)
    fit = dict(games=train["game"].n_unique(), turns=len(train), lines=train["opening"].n_unique())
    del train
    reports = {key: published(report(key)) for key in ("november", "confirm")}
    write_report(REPORTS / "opening-results.json", {"october": fit, **reports})
