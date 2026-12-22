"""Estimate the effect of the opening correction through the return to v6.1."""

import json

import numpy as np
import polars as pl
from compact_reports import write_report
from opening_continuity import bounded_step, positions, prepare, scored, swings
from opening_replay import GAME, continuations, games, valid_through
from opening_sample import paths
from opening_score import compare
from validate_v5 import losses

from swindlefish.opening_selection import BOOK, REPORTS, TRAJECTORIES, read_choice
from swindlefish.opening_stats import groups, paired

C = pl.col
TRAILS = TRAJECTORIES / "departures.parquet"


def sources(sample="return"):
    return pl.concat(
        [games(path, False).with_columns(window=pl.lit(i)) for i, path in enumerate(paths(sample))]
    )


def extend(source, active, name):
    players = source.filter(C("id").str.slice(3, 2).str.contains("^0[0-3]$")).with_columns(
        moves=C("line").str.split(" ")
    )
    return follow_exits(players, active, name)


def follow_exits(players, active, name, *, workers=3, track=()):
    """Search a continuation once until every tracked forecast agrees with v6.1."""
    book = json.loads(BOOK.read_text())
    complete = "clocks" in players.columns
    previous = {f"previous_{k}": C(k) for k in track}
    last = active.filter(C("n") == C("n").max().over("game")).select(
        *GAME, C("n").cast(pl.Int32), previous=C("p"), adjusted=C(name), **previous
    )
    pending = players.join(last, on=GAME, validate="1:1")
    rows = []
    last_live = players["moves"].list.len().max()
    for n in range(2, last_live + 1):
        if pending.is_empty():
            break
        valid = C("live") >= n if complete else valid_through(n)
        batch = pending.filter((C("n") == n - 1) & valid).with_columns(
            line=C("moves").list.head(n).list.join(" ")
        )
        if batch.is_empty():
            pending = pending.filter(C("n") >= n)
            continue
        if complete:
            batch = batch.with_columns(
                **{f"c{i}": C("clocks").list.get(i - 1) for i in range(7, n + 1)}
            )
        print("half-move", n, "searches for", len(batch), "games", flush=True)
        current = continuations(book, batch, workers=workers).join(
            batch.select(*GAME, "previous", "adjusted", "result", *previous),
            on=GAME,
            validate="1:1",
        )
        if not (current["n"] == n).all():
            raise ValueError("Incomplete continuation")
        p = current["p"].to_numpy()
        out = bounded_step(current["previous"].to_numpy(), p, current["adjusted"].to_numpy(), p)
        if not np.all(
            (out > 0)
            & (out < 1)
            & (
                abs(out - p)
                <= abs(current["previous"].to_numpy() - current["adjusted"].to_numpy()) + 1e-12
            )
        ):
            raise ValueError("Invalid return to baseline")
        current = current.with_columns(
            gradual=pl.Series(out),
            **{
                k: pl.Series(
                    bounded_step(
                        current["previous"].to_numpy(), p, current[f"previous_{k}"].to_numpy(), p
                    )
                )
                for k in track
            },
            y=(1 + C("result") * (1 if n % 2 else -1)) / 2,
        ).with_columns(
            p_step=C("p") - (1 - C("previous")),
            gradual_step=C("gradual") - (1 - C("adjusted")),
            different=pl.any_horizontal((C(k) - C("p")).abs() > 1e-12 for k in ("gradual", *track)),
        )
        rows.append(current)
        remaining = current.filter(C("different")).select(
            *GAME, "n", previous=C("p"), adjusted=C("gradual"), **previous
        )
        pending = pl.concat(
            [
                pending.filter(C("n") >= n),
                players.join(remaining, on=GAME, validate="1:1"),
            ]
        )
    return pl.concat(rows)


def loss_change(f, key):
    y = f["y"].to_numpy()
    return pl.Series("delta", losses(y, f[key].to_numpy()) - losses(y, f["p"].to_numpy()))


def totals(source, active, name, extra):
    def sums(rows, key, field):
        return (
            rows.with_columns(loss_change(rows, key))
            .group_by(GAME)
            .agg(C("delta").sum().alias(field))
        )

    games_all = (
        source.select(*GAME, "window")
        .with_row_index("game")
        .join(sums(active, name, "opening"), on=GAME, how="left", maintain_order="left")
        .join(sums(extra, "gradual", "after"), on=GAME, how="left", maintain_order="left")
        .fill_null(0)
    )
    cluster = groups(games_all)
    opening = games_all["opening"].to_numpy()
    # All unsampled games contribute zero to the second term. Inclusion is 1/64.
    after = 64 * games_all["after"].to_numpy()
    return dict(
        games=len(games_all),
        opening=paired(opening, cluster),
        after=paired(after, cluster),
        total=paired(opening + after, cluster),
    )


def report(source, active, name, extra):
    # With an abrupt return only the first transition starts on an adjusted score.
    first = extra.filter(C("n") == C("n").min().over(GAME)).with_columns(
        abrupt_step=C("p") - (1 - C("adjusted"))
    )
    durations = (
        extra.sort("n")
        .group_by(GAME)
        .agg(
            C("different").sum().alias("length"),
            C("different").last().alias("remaining"),
            C("n").max(),
        )
    )
    return dict(
        main=compare(active, ["p", name]),
        per_game_sum=totals(source, active, name, extra),
        active=swings(active, ["p", name]),
        first_exit=swings(first, ["p", "abrupt", "gradual"]),
        departures=swings(extra, ["p", "gradual"]),
        duration=dict(
            games=len(durations),
            median=durations["length"].median(),
            p95=durations["length"].quantile(0.95),
            longest=durations["length"].max(),
            remaining=durations["remaining"].sum(),
            at_limit=durations.filter(C("remaining") & (C("n") == 24)).height,
        ),
    )


if __name__ == "__main__":
    choice = read_choice()
    if choice["name"] != "early_bounded":
        raise ValueError("Expected the early bounded candidate")
    prepare(["return"])
    name = choice["name"]
    source = sources()
    active = scored(positions("return"), choice["model"], [name])
    extra = extend(source, active, name)
    extra.write_parquet(TRAILS)
    result = report(source, active, name, extra)
    write_report(REPORTS / "opening-followup.json", result)
    print(result)
