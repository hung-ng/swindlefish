"""Shared comparisons for the exploratory studies after v6.1."""

import json
from collections import Counter
from pathlib import Path

import numpy as np
import polars as pl
from compact_reports import write_report
from fit_v6 import load
from fit_v61 import OUT, played
from rows_v61 import BASE, V6
from sample_v6 import CAL, TEST
from sample_v61 import MONTH, ROOT
from validate_v5 import compare, losses

from swindlefish.winprob.fit import max_calibration_error, reliability

MODEL = json.loads(OUT.read_text())


def save(filename, data):
    path = Path("docs") / f"next-{filename}.json"
    write_report(path, data)


def game_weights(f):
    return 1 / f.select(pl.len().over("site")).to_series().to_numpy()


def paired(f, p, q, target="result"):
    y = f[target].to_numpy().astype(float)
    if any(
        len(a) != len(f) or not (np.isfinite(a) & (a >= 0) & (a <= 1)).all() for a in (p, q)
    ) or not len(f):
        raise ValueError("Missing or invalid forecast")
    out = compare(f, y, p, q, game_weights(f))
    out["turn"] = compare(f, y, p, q)
    # Match grading_calibration.metrics. Quantile bins keep ties together across all turns.
    out["worst_pp"] = max_calibration_error(reliability(y, q))
    return out


def player_interval(f, p, q, players, *, equal_games=True):
    """Dyadic cluster variance. Unordered rematches contribute only once."""
    y = f["result"].to_numpy()
    d = losses(y, q) - losses(y, p)
    w = game_weights(f) if equal_games else np.ones(len(f))
    avg = np.average(d, weights=w)
    terms = w * (d - avg) / w.sum()
    person = Counter()
    pair = Counter()
    for site, r in zip(f["site"], terms, strict=True):
        a, b = players[site]
        person[a] += r
        person[b] += r
        pair[tuple(sorted([a, b]))] += r
    v = sum(r * r for r in person.values()) - sum(r * r for r in pair.values())
    if v < 0:
        return None
    return [avg - 1.96 * np.sqrt(v), avg + 1.96 * np.sqrt(v)]


def separate(*frames):
    seen = set()
    for f in frames:
        ids = set(f["site"])
        if not ids or None in ids or not seen.isdisjoint(ids):
            raise ValueError("Repeated game or missing identifier")
        seen.update(ids)


def classical():
    groups = {}
    for name, month, folder, count in [
        ("september", CAL, BASE, 32000),
        ("october", TEST, V6 / "d12-k10-n100-classical", 800),
        ("november", MONTH, ROOT / "classical", 1600),
    ]:
        f = played(load([month], folder=folder))
        if f["site"].n_unique() != count:
            raise ValueError("Unexpected panel")
        groups[name] = f
    separate(*groups.values())
    return groups
