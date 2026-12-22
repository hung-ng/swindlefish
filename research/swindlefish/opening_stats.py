"""Paired comparisons for the opening studies."""

import numpy as np
import polars as pl


def groups(f: pl.DataFrame):
    """Index games, sample windows, players and pairs for the same rows.

    Player indices cover all White seats followed by all Black seats. The
    opening samples use fixed-width player IDs, so sorting the two IDs before
    concatenating them groups rematches even when the players switch colors.
    """

    def ids(x):
        return x.rank("dense").to_numpy().astype(int) - 1

    a, b = f["white"], f["black"]
    pair = f.select(
        pl.when(pl.col("white") < pl.col("black"))
        .then(pl.col("white") + pl.col("black"))
        .otherwise(pl.col("black") + pl.col("white"))
    ).to_series()
    return ids(f["game"]), ids(f["window"]), ids(pl.concat([a, b])), ids(pair)


def paired(delta: np.ndarray, cluster, by_game: bool = False) -> list[float]:
    """Return the mean difference and bounds of the widest 95% interval.

    Each turn gets equal weight by default. With by_game, each game gets
    equal weight across all its turns.
    """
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
