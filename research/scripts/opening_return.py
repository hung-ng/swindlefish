"""Check a gradual return to v6.1 on the selected exits and in complete games."""

import json
import subprocess
from pathlib import Path

import numpy as np
import polars as pl
from compact_reports import write_report
from grading_replay import records, validate
from grading_search import PLAN, ROOT, november
from opening_continuity import (
    METHODS,
    TRAJECTORIES,
    bounded_step,
    exit_steps,
    limit_updates,
    positions,
    read_choice,
    scored,
    swings,
)
from opening_fit import offsets, taper
from opening_sample import REPORTS, identity, paths
from opening_search import BOOK
from replay_v62 import public
from rows_v6 import parse
from score_replay_v62 import clustered
from validate_v5 import losses

C = pl.col


def departures(choice):
    name = choice["name"]
    f = scored(positions("holdout"), choice["model"], [name])
    x = exit_steps(f, pl.read_parquet(TRAJECTORIES / "exits.parquet"), ["p", name])
    # At an exit the desired correction is zero. Apply one more bounded update.
    after = x["after"].to_numpy()
    prior = x[name].to_numpy()
    gradual = bounded_step(x["p"].to_numpy(), after, prior, after)
    x = x.with_columns(return_step=pl.Series(gradual - (1 - prior)))
    residual = abs(gradual - after)
    return dict(steps=swings(x, ["p", name, "return"]), remaining=int((residual > 1e-12).sum()))


def roster():
    games = november()
    validate(games, ROOT / "november", PLAN)
    files = [p for s in ("october", "november", "confirm", "holdout") for p in paths(s)]
    files.extend(Path("data/opening-clock/windows").glob("2026-11-*.parquet"))
    ids = [identity(g["site"]) for g in games]
    used = (
        pl.scan_parquet(files, extra_columns="ignore")
        .filter(C("id").is_in(ids))
        .select("id")
        .collect()["id"]
    )
    for game, site in zip(games, ids, strict=True):
        g = parse(game["pgn"])
        if (
            site not in used
            and g["base_seconds"] == 180
            and g["increment"] == 0
            and g["clock"][:2] == [180, 180]
            and len(g["moves"]) >= 3
            and all(c <= d for d, c in zip(g["clock"], g["clock"][2:], strict=False))
        ):
            yield game, g["moves"]


def full_positions(jobs=None, folder=ROOT / "november"):
    book = json.loads(BOOK.read_text())["lines"]
    rows = []
    with subprocess.Popen(
        ["node", "bench/openingGames.mjs"],
        cwd="app",
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as proc:
        try:
            for game, moves in roster() if jobs is None else jobs:
                lines, _ = records(game, folder)
                print(json.dumps(dict(job=public(game), lines=lines)), file=proc.stdin, flush=True)
                forecasts = json.loads(proc.stdout.readline())
                if len(forecasts) != len(moves):
                    raise ValueError("Missing live positions")
                for n, p in enumerate(forecasts):
                    prefix = " ".join(moves[:n]) if 0 < n <= 6 else ""
                    wide = game["white"] == (n % 2 == 0)
                    y = game["result"] if n % 2 else 1 - game["result"]
                    rows.append(
                        (game["id"], n, prefix, f"{n}/{str(wide).lower()}", p, y, prefix in book)
                    )
        finally:
            proc.stdin.close()
        if proc.wait():
            raise RuntimeError("App replay failed")
    return pl.DataFrame(
        rows, schema=["game", "n", "opening", "cell", "p", "y", "active"], orient="row"
    )


def follow(f, model):
    p, n, active = (f[k].to_numpy() for k in ["p", "n", "active"])
    target = taper(p, offsets(f, model, "shared"), np.maximum(n, 3))
    out = limit_updates(p, np.where(active, target, p), n, 1, int(n.max()))
    f = f.with_columns(abrupt=pl.Series(np.where(active, out, p)), gradual=pl.Series(out))
    names = ["p", "abrupt", "gradual"]
    live = f.with_columns(**{k + "_step": C(k) - (1 - C(k).shift(1)) for k in names}).filter(
        C("n") > 0
    )
    after = live.filter(~C("active"))
    waiting = (C("p") - C("gradual")).abs() > 1e-12
    counts = after.group_by("game", maintain_order=True).agg(
        waiting.sum().alias("duration"), waiting.last().alias("at_end")
    )

    def compare(rows, a, b):
        y = rows["y"].to_numpy()
        delta = losses(y, rows[a].to_numpy()) - losses(y, rows[b].to_numpy())
        return clustered(rows["game"].to_numpy(), delta)

    return dict(
        games=live["game"].n_unique(),
        turns=len(live),
        active=live["active"].sum(),
        steps=swings(live, names),
        after=swings(after, names),
        duration=dict(
            games=len(counts),
            positive=int((counts["duration"] > 0).sum()),
            median=counts["duration"].median(),
            p95=counts["duration"].quantile(0.95),
            max=counts["duration"].max(),
            at_end=counts["at_end"].sum(),
        ),
        versus_base=compare(live, "gradual", "p"),
        after_versus_abrupt=compare(after, "gradual", "abrupt"),
    )


if __name__ == "__main__":
    choice = read_choice()
    if METHODS[choice["name"]] != (1, 6):
        raise ValueError("This diagnostic requires the early bounded candidate")
    result = dict(exits=departures(choice), complete=follow(full_positions(), choice["model"]))
    write_report(REPORTS / "opening-return.json", result)
    print(result)
