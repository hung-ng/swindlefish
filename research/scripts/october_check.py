"""Check the fixed private forecasts on reserved October games."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import polars as pl
from clock_v62 import MODEL as SHORT
from compact_reports import write_report
from extension_arena import identity, search_games
from extension_clocks import MODEL, bands, forecasts, load
from extension_compress import cases, infer, probabilities, sample
from extension_later import outcomes, predict
from extension_sample import CANDIDATE, EARLIER, clock_panel
from extension_sample import ROOT as NOVEMBER
from next_policy import by_game, independent_games, interval
from next_score import paired
from next_time import live
from rows_v6 import parse
from sample_v6 import ROOT as V6
from sample_v6 import TEST, WINDOWS, read

from swindlefish.data.extract import parse_headers
from swindlefish.winprob.clock_v62 import clock_risk

ROOT = Path("data/extension/october")
COUNT = 2000
MOVES = 250


def full_clocks(game):
    base = game["base_seconds"]
    return base > 0 and game["starts"] == (base, base) and game["clock"][:2] == [base, base]


def roster():
    windows = []
    seen = set()
    for i in range(WINDOWS):
        path = f"{TEST}-{i}"
        earlier = pl.read_parquet(V6 / "d6-k10-n500" / f"{path}.games.parquet", columns=["site"])
        seen.update(identity(site) for site in earlier["site"])
        decisions = (V6 / "mistakes" / f"test-{path}.jsonl").read_text().splitlines()
        seen.update(identity(json.loads(line)["site"]) for line in decisions)
    for i in range(WINDOWS):
        games = []
        for text in read(V6 / "windows" / f"{TEST}-{i}.zst")[2000:]:
            header = parse_headers(text.partition("\n\n")[0])
            if not header["UTCDate"].startswith("2026.10."):
                raise ValueError("Expected October 2026 games")
            g = parse(text)
            if not g or not full_clocks(g):
                continue
            uid = identity(g["site"])
            if uid in seen:
                raise ValueError("Repeated or previously scored game")
            seen.add(uid)
            games.append(g)
            if len(games) == COUNT:
                break
        if len(games) != COUNT:
            raise ValueError("Missing October games")
        windows.append(games)
    return windows


def analyze(item):
    i, games = item
    rows = search_games(ROOT / f"{i}.json", games[:MOVES])
    clocks = clock_panel(i, games)
    print(i, len(rows), len(clocks), flush=True)
    return rows, clocks


def collect():
    ROOT.mkdir(parents=True, exist_ok=True)
    windows = roster()
    people = {
        identity(g["site"]): {g["white_id"], g["black_id"]}
        for games in windows
        for g in games[:MOVES]
    }
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(analyze, enumerate(windows)))
    rows = [r for decisions, _ in results for r in decisions]
    return rows, pl.concat([f for _, f in results], how="vertical_relaxed"), people


def measure(groups, truth, risk):
    # Collapse turns only after filtering. A two-turn game may straddle two risk bands.
    return dict(
        turns=len(truth),
        games=int(groups.max()) + 1,
        observed=by_game(groups, truth).mean(),
        predicted=by_game(groups, risk).mean(),
        bias=interval(by_game(groups, risk - truth)),
        brier=by_game(groups, (risk - truth) ** 2).mean(),
    )


def warning_check(rows, result, people, packed):
    group, full, small, ref, risk, truth, played = probabilities(rows, result, packed)
    trial = np.array([pair[0]["risk"] for pair in result["predictions"]])
    hits = np.array([np.argmax(pair[0]["p"]) for pair in result["predictions"]]) == played

    def comparison(mask):
        g = np.unique(group[mask], return_inverse=True)[1]
        scores = {}
        for name, p, hit in (
            ("trial", trial, hits),
            ("full", ref, full.argmax(1) == played),
            ("dynamic8", risk, small.argmax(1) == played),
        ):
            scores[name] = measure(g, truth[mask], p[mask]) | {
                "accuracy": by_game(g, hit[mask]).mean()
            }
            if name != "trial":
                delta = (p - truth) ** 2 - (trial - truth) ** 2
                scores[name]["vs_trial"] = interval(by_game(g, delta[mask]))
                scores[name]["accuracy_change"] = interval(
                    by_game(g, (hit.astype(float) - hits)[mask])
                )
        return scores

    selected, _ = independent_games(set(), people)
    unique = np.array([row["game"] in selected for row in rows])
    rating = np.array([r["x"]["stm"] for r in rows])
    start = np.array([r["x"]["base"] for r in rows])
    increment = np.array([r["x"]["inc"] for r in rows])
    masks = {
        "under1500": rating < 1500,
        "1500to1899": (rating >= 1500) & (rating < 1900),
        "1900up": rating >= 1900,
        "under180": start < 180,
        "180up": start >= 180,
        "increment": increment > 0,
        "no_increment": increment == 0,
    }
    for lo, hi in ((0, 10), (10, 20), (20, 30), (30, 40), (40, 101)):
        masks[f"risk_{lo}up"] = (risk >= lo / 100) & (risk < hi / 100)
    calibration = {}
    for name, use in masks.items():
        g = np.unique(group[use], return_inverse=True)[1]
        calibration[name] = measure(g, truth[use], risk[use])
    return dict(
        all=comparison(np.ones(len(rows), dtype=bool)),
        independent=comparison(unique),
        dynamic8=calibration,
    )


def score_change(f, a, b):
    change = paired(f, a, b)["turn"]
    return [change["delta"], *change["ci"]]


def clock_check(frame, params):
    p = forecasts(frame, params)
    played = ~frame["flagged"].to_numpy()
    flag = clock_risk(MODEL, json.loads(SHORT.read_text()), frame)
    board = {k: live(frame, x, flag) for k, x in p.items()}

    def compare(mask, scores):
        a, b, c = (scores[k][mask] for k in ("original", "fixed", "pooled"))
        f = frame.filter(mask)
        return dict(
            games=f["site"].n_unique(),
            turns=len(f),
            fixed_vs_original=score_change(f, a, b),
            pooled_vs_original=score_change(f, a, c),
            pooled_vs_fixed=score_change(f, b, c),
        )

    return dict(
        played=compare(played, p),
        under1500_short=compare(played & (bands(frame) == 0), p),
        live=compare(np.ones(len(frame), dtype=bool), board),
    )


def full_start_check(params):
    # The historical samplers used PGN headers alone to detect reduced starting clocks.
    checks = {}
    for name, folder in [("early", EARLIER), ("candidate", CANDIDATE), ("extension", NOVEMBER)]:
        sites = {
            g["site"]
            for i in range(WINDOWS)
            for text in read(folder / f"{i}.zst")
            if full_clocks(g := parse(text))
        }
        f = load(folder).filter(pl.col("site").is_in(sites) & ~pl.col("flagged"))
        p = forecasts(f, params)
        a, b = ("fixed", "pooled") if folder == NOVEMBER else ("original", "fixed")
        checks[name] = dict(games=len(sites), turns=len(f), change=score_change(f, p[a], p[b]))
        if folder == CANDIDATE:
            rows, result = sample("november")
            keep = {identity(s) for s in sites}
            use = np.array([r["game"] in keep for r in rows])
            group, first, loss = outcomes(rows, result["predictions"])
            g = np.unique(group[use], return_inverse=True)[1]
            checks["moves"] = dict(
                games=int(g.max()) + 1,
                turns=int(use.sum()),
                accuracy_change=interval(by_game(g, np.diff(first[use].astype(float)).ravel())),
                brier_change=interval(by_game(g, np.diff(loss[use]).ravel())),
            )
    return checks


def run(rows, frame, people):
    params = json.loads(Path("docs/extension-clocks.json").read_text())["params"]
    result = predict(rows, ROOT / "predictions.json")
    packed = infer("dynamic8", "october", cases(rows))
    write_report(
        Path("docs/october-check.json"),
        dict(
            games=COUNT * WINDOWS,
            warnings=warning_check(rows, result, people, packed),
            clocks=clock_check(frame, params),
            november_full_starts=full_start_check(params),
        ),
    )


if __name__ == "__main__":
    run(*collect())
