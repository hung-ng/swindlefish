"""Train a specialist for Lichess turns under three displayed seconds."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from itertools import islice
from pathlib import Path

import numpy as np
import polars as pl
from compact_reports import write_report
from failure_v61 import estimate
from generate_v4_goldens import to_pgn
from rows_v6 import GAMES_PER_TEST_WINDOW, Search, parse, replay
from rows_v61 import BASE, EXTRA
from sample_v6 import CAL, COUNT, TEST, TRAIN, WINDOWS, read
from sample_v6 import ROOT as V6
from sample_v61 import MONTH, ROOT
from sklearn.ensemble import HistGradientBoostingClassifier
from v5_rows import flag_turn
from validate_v5 import losses
from validate_v6 import outcome_loss

from swindlefish.winprob.clock_v62 import baseline, boundary, clock_risk, short_risk
from swindlefish.winprob.trees import export_model
from swindlefish.winprob.v5 import CLOCK, GEOMETRY, enrich, evaluate, matrix
from swindlefish.winprob.v6 import calibrate_logit
from swindlefish.winprob.v61 import forecasts

WORK = Path("data/v62/clock")
MODEL = Path("app/src/model/modelClockV62.json")
OLD = MODEL.with_name("modelV61.json")
# Search depth, first valid game and exclusive end in each November window.
HOLDOUT = {"extra": (6, 1250, 4250), "deep": (12, 1250, 1500), "extension": (12, 1500, 4250)}
PACE = (
    "stm_last_spent",
    "stm_recent_spent",
    "opp_last_spent",
    "opp_recent_spent",
    "stm_clock_drain",
    "stm_fast_moves5",
    "opp_fast_moves5",
)
BOARD = (
    "stm_legal_moves",
    "opp_legal_moves",
    "in_check",
    "plies_since_capture",
    *(
        f"{side}_{piece}"
        for side in ("stm", "opp")
        for piece in ("pawns", "knights", "bishops", "rooks", "queens")
    ),
)
ALL = (*CLOCK, "gap", "stm_rating", "opp_rating", *PACE, *BOARD, *GEOMETRY)


class NoSearch:
    """Use the common board replay, dropping every engine-dependent column."""

    def evaluate(self, _fen, _depth):
        return "cp", 0


def low_plies(game):
    n = len(game["moves"])
    before = [game["base_seconds"], *game["clock"]]
    return [i for i in range(1, n + int(flag_turn(game))) if before[i - 1] < 3]


def valid_games(raw, start, end):
    return islice((g for text in raw if (g := parse(text)) is not None), start, end)


def extract(root, month, index, *, engine=None, sample=None):
    trial = month == MONTH
    if trial != (engine is not None) or month not in [*TRAIN, CAL, TEST, MONTH]:
        raise ValueError("Unexpected month or engine mode")
    if trial and (sample not in HOLDOUT or root != ROOT):
        raise ValueError("Unexpected November sample")
    suffix = sample if trial else ("extra" if root == ROOT else "base")
    file = WORK / f"{month}-{index}-{suffix}.parquet"
    roster = file.with_suffix(".games.parquet")
    if file.exists() and roster.exists():
        return
    start = time.monotonic()
    raw = read(root / "windows" / f"{month}-{index}.zst")
    if trial:
        depth, first, last = HOLDOUT[sample]
        games = valid_games(raw, first, last)
    else:
        depth = 6
        folder = EXTRA if root == ROOT else BASE if month != TEST else V6 / "d6-k10-n500"
        source = pl.read_parquet(folder / f"{month}-{index}.games.parquet", columns=["site"])
        games = valid_games(raw, 0, GAMES_PER_TEST_WINDOW if month == TEST else COUNT)
    rows = []
    stats = []
    for game in games:
        site = game["site"]
        low = low_plies(game)
        n = len(game["moves"])
        stats.append((site, n - 1 + flag_turn(game), len(low)))
        if not low:
            continue
        selected = [i for i in low if i < n]
        for row in replay(game, engine or NoSearch(), depth, 2 if trial else 0, selected=selected):
            if row["stm_clock"] < 3:
                rows.append(row)
    ids = pl.DataFrame(stats, schema=["site", "turns", "low"], orient="row")
    if not trial and not ids["site"].equals(source["site"]):
        raise ValueError(f"Unexpected roster in {file}")
    data = enrich(pl.DataFrame(rows, infer_schema_length=None))
    if not trial:
        data = data.select("site", "flagged", "result", *ALL)
    if len(data) != ids["low"].sum():
        raise ValueError("Low-clock decision count mismatch")
    data.write_parquet(file)
    ids.write_parquet(roster)
    print(file, len(ids), len(data), round(time.monotonic() - start, 1), flush=True)


def prepare():
    WORK.mkdir(parents=True, exist_ok=True)
    for month in [*TRAIN, CAL, TEST]:
        for root in [V6, ROOT] if month in TRAIN else [V6]:
            for i in range(WINDOWS):
                extract(root, month, i)


def panel(months, windows=range(WINDOWS), *, sample="extra"):
    def suffixes(month):
        if month in TRAIN:
            return ["base", "extra"]
        return [sample if month == MONTH else "base"]

    paths = [
        WORK / f"{month}-{i}-{suffix}.parquet"
        for month in months
        for suffix in suffixes(month)
        for i in windows
    ]
    ids = pl.concat(
        [
            pl.read_parquet(f.with_suffix(".games.parquet")).with_columns(
                window=pl.lit(int(f.stem.split("-")[2]))
            )
            for f in paths
        ]
    )
    frame = pl.read_parquet(paths)
    if ids["site"].n_unique() != len(ids) or len(frame) != ids["low"].sum():
        raise ValueError("Duplicate games or incomplete rows")
    if frame.select(pl.struct("site", "ply").n_unique()).item() != len(frame):
        raise ValueError("Duplicate turns")
    return frame, ids


def summary(frame, ids):
    return dict(
        games=len(ids),
        turns=int(ids["turns"].sum()),
        low_games=frame["site"].n_unique(),
        low_turns=len(frame),
        flags=int(frame["flagged"].sum()),
    )


def metrics(y, p):
    y = np.asarray(y, dtype=float)
    order = np.argsort(p, kind="stable")
    errors = [abs(float(np.mean(p[g] - y[g]))) for g in np.array_split(order, min(10, len(y)))]
    return dict(
        predicted=float(p.mean()),
        brier=float(np.mean((p - y) ** 2)),
        log_loss=float(losses(y, p).mean()),
        worst_decile=max(errors),
    )


def candidates():
    ratings = (*CLOCK, "gap", "stm_rating", "opp_rating")
    for name, features in [
        ("clocks", CLOCK),
        ("ratings", ratings),
        ("pace", (*ratings, *PACE)),
        ("board", (*ratings, *BOARD, *GEOMETRY)),
        ("pace_position", (*ratings, *PACE, *BOARD)),
        ("full", ALL),
    ]:
        yield name, features, 95, 23
    yield "full_deep", ALL, 165, 31


def fit(train, calibration, features, n, leaves):
    model = HistGradientBoostingClassifier(
        learning_rate=0.08,
        max_iter=n,
        max_leaf_nodes=leaves,
        min_samples_leaf=180,
        early_stopping=False,
        l2_regularization=12,
        random_state=62,
        monotonic_cst=[{"stm_clock": -1, "opp_clock": 1}.get(k, 0) for k in features],
    )
    model.fit(matrix(train, features), train["flagged"].to_numpy())
    tree = export_model(model, features, digits=10)
    scale = calibrate_logit(evaluate(tree, calibration), calibration["flagged"].to_numpy())
    return dict(tree=tree, calibration=scale)


def save(path, content, *, indent=None):
    temp = path.with_suffix(".partial")
    separators = None if indent else (",", ":")
    temp.write_text(
        json.dumps(content, indent=indent, separators=separators, allow_nan=False) + "\n"
    )
    temp.replace(path)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select():
    train, a = panel(TRAIN)
    calibration, b = panel([CAL], range(4))
    check, c = panel([CAL], range(4, WINDOWS))
    october, d = panel([TEST])
    ids = pl.concat([a, b, c, d])
    if ids["site"].n_unique() != len(ids):
        raise ValueError("Games cross partitions")
    bundle = json.loads(OLD.read_text())
    data = pl.concat([check, october])
    floor = boundary(bundle, data)
    y = data["flagged"].to_numpy().astype(float)

    def compare(p):
        return dict(
            pooled=metrics(y, p),
            september=metrics(y[: len(check)], p[: len(check)]),
            october=metrics(y[len(check) :], p[len(check) :]),
        )

    results = {"v61": compare(baseline(bundle, data))}
    eligible = {}
    for name, features, rounds, leaves in candidates():
        t = time.monotonic()
        candidate = fit(train, calibration, features, rounds, leaves)
        p = short_risk(candidate, data, floor)
        results[name] = compare(p)
        stats = results[name]["pooled"]
        print(name, stats, round(time.monotonic() - t, 1), flush=True)
        if all(stats[k] < results["v61"]["pooled"][k] for k in ("brier", "log_loss")):
            eligible[name] = candidate
    if not eligible:
        raise ValueError("No clock candidate improved both scoring rules")
    name = min(eligible, key=lambda k: results[k]["pooled"]["brier"])
    save(MODEL, eligible[name])
    freeze = dict(
        v61_sha256=sha(OLD),
        selected=name,
        sha256=sha(MODEL),
        train=summary(train, a),
        calibration=summary(calibration, b),
        september=summary(check, c),
        october=summary(october, d),
        models=results,
    )
    save(WORK / "selection.json", freeze)
    print("selected", name, sha(MODEL), flush=True)


def diagnostics(frame, ids, bundle, specialist):
    p, draw, old, live = forecasts(bundle, frame)
    new = clock_risk(bundle, specialist, frame)
    floor = boundary(bundle, frame)
    y = frame["flagged"].to_numpy().astype(float)
    t = frame["stm_clock"].to_numpy()
    increment = frame["increment"].to_numpy() > 0
    check = frame["in_check"].to_numpy().astype(bool)
    last = frame["stm_last_spent"].to_numpy()
    info = ids.with_row_index("game")
    game = (
        frame.select("site")
        .join(info, on="site", validate="m:1", maintain_order="left")["game"]
        .to_numpy()
    )

    def evaluate_group(truth, a, b, mask):
        u, v, outcome = a[mask], b[mask], truth[mask]
        return dict(
            turns=len(outcome),
            games=len(np.unique(game[mask])),
            observed=float(outcome.mean()),
            v61=metrics(outcome, u),
            specialist=metrics(outcome, v),
            brier_change=estimate(game[mask], (v - outcome) ** 2 - (u - outcome) ** 2),
            loss_change=estimate(game[mask], losses(outcome, v) - losses(outcome, u)),
        )

    masks = {
        "all": np.ones(len(y), dtype=bool),
        "0s": t == 0,
        "1s": t == 1,
        "2s": t == 2,
        "with_increment": increment,
        "no_increment": ~increment,
        "in_check": check,
        "not_in_check": ~check,
        "both_under_3s": frame["opp_clock"].to_numpy() < 3,
        "positive_base": frame["base_seconds"].to_numpy() > 0,
        "zero_base": frame["base_seconds"].to_numpy() == 0,
        "first_reply": frame["ply"].to_numpy() == 1,
        "1s_no_check_fast": (t == 1) & ~check & (last == 0),
        "1s_in_check_fast": (t == 1) & check & (last == 0),
        "1s_no_check_slow": (t == 1) & ~check & (last >= 2),
    }
    result = {name: evaluate_group(y, old, new, mask) for name, mask in masks.items() if mask.any()}
    can_lose = frame["can_lose"].to_numpy()
    adjusted = p * (1 - new) + 0.5 * new * (~can_lose)
    truth = frame["result"].to_numpy()
    score = evaluate_group(truth, live, adjusted, masks["all"])

    def wdl(risk, expected):
        return outcome_loss(truth, expected, (1 - risk) * draw + risk * (~can_lose))

    base_loss = wdl(old, live)
    adjusted_loss = wdl(new, adjusted)
    score["wdl"] = dict(
        v61=float(base_loss.mean()),
        specialist=float(adjusted_loss.mean()),
        change=estimate(game, adjusted_loss - base_loss),
    )

    def sensitivity(delta):
        counts = np.bincount(game)
        observed = counts > 0
        means = np.bincount(game, weights=delta)[observed] / counts[observed]
        windows = ids["window"].to_numpy()[game]
        return dict(
            equal_game_weight=estimate(np.arange(len(means)), means),
            by_window={str(i): float(delta[windows == i].mean()) for i in np.unique(windows)},
        )

    result["all"]["brier_sensitivity"] = sensitivity((new - y) ** 2 - (old - y) ** 2)
    score["loss_sensitivity"] = sensitivity(losses(truth, adjusted) - losses(truth, live))
    score["change_by_second"] = {
        f"{i}s": estimate(game[t == i], (losses(truth, adjusted) - losses(truth, live))[t == i])
        for i in (0, 1, 2)
        if (t == i).any()
    }
    coverage = len(frame) / ids["turns"].sum()
    score["all_turns_loss_change"] = coverage * score["loss_change"]["mean"]
    return dict(
        sample=summary(frame, ids),
        drawn_flags=int(((y == 1) & (truth == 0.5)).sum()),
        material_disagreements=int(((y == 1) & (truth != 0.5 * (~can_lose))).sum()),
        coverage=coverage,
        at_floor=int((new == floor).sum()),
        risk=result,
        live_score=score,
    )


def golden_cases():
    """A synthetic Danish Gambit ending with the mover in check at timeout."""
    bundle = json.loads(OLD.read_text())
    model = json.loads(MODEL.read_text())
    moves = ["e2e4", "e7e5", "d2d4", "e5d4", "c2c3", "d4c3", "f1c4", "c3b2", "c1b2", "f8b4"]
    for base, inc, clock in [
        (15, 0, [15, 15, 3, 4, 2, 2, 1, 2, 0, 2]),
        (0, 1, [1, 1, 2, 2, 1, 2, 1, 3, 1, 3]),
    ]:
        pgn = to_pgn(
            dict(
                site="https://lichess.org/clockv62",
                white_score=0,
                white_elo=1700,
                black_elo=1500,
                base_seconds=base,
                increment=inc,
                white_title="",
                black_title="",
                termination="Time forfeit",
                moves=moves,
                clock=clock,
                eval_cp=[0] * len(moves),
            )
        )
        game = parse(pgn)
        data = replay(game, NoSearch(), 6, 2, selected=list(range(1, len(moves))))
        frame = enrich(pl.DataFrame(data, infer_schema_length=None))
        score, _, before, _ = forecasts(bundle, frame)
        risk = clock_risk(bundle, model, frame)
        yield dict(
            pgn=pgn,
            checks=[
                dict(ply=i + 1, score=s, before=p, flag=q, live=s * (1 - q))
                for i, (s, p, q) in enumerate(zip(score, before, risk, strict=True))
            ],
        )


def goldens():
    save(MODEL.with_name("goldensClockV62.json"), list(golden_cases()))


def test_panel():
    frozen = json.loads((WORK / "selection.json").read_text())
    if frozen["sha256"] != sha(MODEL) or frozen["v61_sha256"] != sha(OLD):
        raise ValueError("Refusing to test a modified candidate or reference")
    for sample, (depth, _, _) in HOLDOUT.items():
        missing = [
            i
            for i in range(WINDOWS)
            if not all((WORK / f"{MONTH}-{i}-{sample}{s}.parquet").exists() for s in ("", ".games"))
        ]
        if missing:
            with Search(1 if depth == 6 else 16) as engine:
                engine.send("setoption name Use NNUE value false")
                for i in missing:
                    extract(ROOT, MONTH, i, engine=engine, sample=sample)
    frame, ids = panel([MONTH])
    other = [p for p in WORK.glob("*.games.parquet") if not p.name.startswith(MONTH)]
    if set(ids["site"]) & set(pl.read_parquet(other, columns=["site"])["site"]):
        raise ValueError("Earlier games in the November sample")
    bundle, model = json.loads(OLD.read_text()), json.loads(MODEL.read_text())
    result = diagnostics(frame, ids, bundle, model)
    deep, subset = panel([MONTH], sample="deep")
    shallow = frame.join(subset.select("site"), on="site", how="semi", maintain_order="left")
    keys = ["site", "flagged", "result", "fen", *ALL]
    if len(subset) != 250 * WINDOWS or not shallow.select(keys).equals(deep.select(keys)):
        raise ValueError("Different turns or clocks across depths")
    paired = {}
    for depth, f in [(6, shallow), (12, deep)]:
        summary = diagnostics(f, subset, bundle, model)
        paired[str(depth)] = dict(
            sample=summary["sample"], risk=summary["risk"]["all"], live_score=summary["live_score"]
        )
    extra, tail = panel([MONTH], sample="extension")
    if not ids.sort("site").equals(pl.concat([subset, tail]).sort("site")):
        raise ValueError("Mismatched depth-12 roster")
    full = frame.select("site", "ply").join(
        pl.concat([deep, extra]), on=["site", "ply"], validate="1:1", maintain_order="left"
    )
    if not frame.select(keys).equals(full.select(keys)):
        raise ValueError("Mismatched depth-12 turns")
    extended = diagnostics(full, ids, bundle, model)
    if extended["risk"] != result["risk"]:
        raise ValueError("Search depth changed the clock forecast")
    write_report(
        Path("docs/v62-clock.json"),
        dict(
            selection=frozen,
            november=result,
            paired=paired,
            depth12_live_score=extended["live_score"],
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = {"prepare": prepare, "fit": select, "goldens": goldens, "test": test_panel}
    parser.add_argument("action", choices=actions)
    actions[parser.parse_args().action]()
