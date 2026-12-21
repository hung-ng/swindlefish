"""Summarize actual browser reviews. Intervals treat games as independent units."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import polars as pl
from fit_mistake import build
from fit_policy_v61 import controls
from label_replay_v62 import checked, read
from policy_v61 import move_arrays, summarize
from replay_v62 import MONTH, ROOT, WINDOWS, build_id, sample
from validate_v5 import compare, losses

from swindlefish.winprob.fit import max_calibration_error, reliability

REPORT = Path("docs/v62-replay.json")
MODELS = ("v2", "v4", "v6", "played")
POLICIES = ("human", "maia")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check_manifest(folder, jobs):
    m = read(folder / "manifest.json")
    mode = m["mode"]
    assets = ROOT / ("build-" + mode + ("-" + m["policy"] if "policy" in m else ""))
    if m["sample"] != hashlib.sha256(json.dumps(jobs).encode()).hexdigest() or m[
        "build"
    ] != build_id(assets):
        raise ValueError("Game roster or browser bundle changed")
    return m


def clustered(site, diff):
    ids, inv = np.unique(site, return_inverse=True)
    delta = float(np.mean(diff))
    se = np.linalg.norm(np.bincount(inv, weights=diff - delta)) / len(diff)
    return dict(games=len(ids), n=len(diff), delta=delta, ci=[delta - 1.96 * se, delta + 1.96 * se])


def influence(site, diff):
    """Check how much any one game's turns move the equally weighted result."""
    _, inv = np.unique(site, return_inverse=True)
    game_deltas = np.bincount(inv, weights=diff) / np.bincount(inv)
    if len(game_deltas) < 2:
        return None
    reduced = (game_deltas.sum() - game_deltas) / (len(game_deltas) - 1)
    return dict(
        improved=int((game_deltas < 0).sum()),
        tied=int((game_deltas == 0).sum()),
        leave_one_out=[float(reduced.min()), float(reduced.max())],
    )


def summarize_frame(f):
    y = f["y"].to_numpy()
    columns = {name: f[name].to_numpy() for name in MODELS}
    w = 1.0 / f["n"].to_numpy()
    stats = {}
    for k, p in columns.items():
        if not np.isfinite(p).all() or ((p < 0) | (p > 1)).any():
            raise ValueError("Invalid probability")
        bins = reliability(y, p)
        stats[k] = dict(
            game_loss=np.average(losses(y, p), weights=w),
            turn_loss=losses(y, p).mean(),
            brier=np.mean((y - p) ** 2),
            worst_pp=max_calibration_error(bins),
            bins=bins,
        )
    out = dict(games=f["site"].n_unique(), turns=len(f), models=stats)
    for name, weight in [("per_game", w), ("per_turn", None)]:
        out[name] = {
            k: compare(f, y, q, columns["played"], weight)
            for k, q in columns.items()
            if k != "played"
        }
    out["influence"] = influence(
        f["site"].to_numpy(), losses(y, columns["played"]) - losses(y, columns["v6"])
    )
    own = f["own"].to_numpy()
    for name, m in [
        ("reviewed", own),
        ("opponent", ~own),
        ("tagged", f["tagged"].to_numpy()),
        ("low_time", f["stm"].to_numpy() < 3),
    ]:
        if m.any():
            out[name] = compare(f.filter(m), y[m], columns["v6"][m], columns["played"][m])
    return out


def duration(v):
    a = np.asarray(v)
    return dict(
        count=len(a), p50=float(np.median(a)), p90=float(np.quantile(a, 0.9)), total=float(a.sum())
    )


def stage_summary(frame):
    y = frame["y"].to_numpy()
    out = {}
    for stage in ["seed", "two", "middle"]:
        col = frame[stage]
        m = col.is_not_null().to_numpy()
        if m.any():
            before = col.to_numpy()[m]
            after = frame["played"].to_numpy()[m]
            delta = np.abs(after - before)
            out[stage] = dict(
                scores=compare(frame.filter(m), y[m], before, after),
                mean_abs=delta.mean(),
                over5pp=int((delta > 0.05).sum()),
            )
    return out


def checked_rows(job, record):
    # Validate FENs, sides, legal search widths and all positions, including the final state.
    decisions = list(checked(job, record))
    steps = [{row["ply"]: row for row in step["rows"]} for step in record["steps"]]
    expected_steps = sorted({0, 2, (job["plies"] + 1) // 2})
    if [s["n"] for s in record["steps"]] != expected_steps or (steps[0] and not job["tagged"]):
        raise ValueError("Invalid initial or intermediate review")
    for step, lookup in zip(record["steps"], steps, strict=True):
        if len(lookup) != len(step["rows"]) or not set(lookup) <= set(range(1, job["plies"] + 1)):
            raise ValueError("Invalid partial board")
    middle = next(
        (
            lookup
            for lookup, step in zip(steps, record["steps"], strict=True)
            if step["n"] == (job["plies"] + 1) // 2
        ),
        {},
    )
    two = next(
        lookup for lookup, step in zip(steps, record["steps"], strict=True) if step["n"] == 2
    )
    turns = []
    for r in record["rows"][1:]:
        ply = r["ply"]
        turns.append(
            {k: r[k] for k in (*MODELS, "own", "stm", "ply")}
            | dict(
                y=job["result"] if r["white"] else 1 - job["result"],
                site=job["id"],
                tagged=job["tagged"],
                n=job["plies"] - 1,
                window=job["window"],
                seed=steps[0].get(ply, {}).get("played"),
                two=two.get(ply, {}).get("played"),
                middle=middle.get(ply, {}).get("played"),
            )
        )
    return turns, decisions


def same_search(original, review):
    if (
        original["id"] != review["id"]
        or original["engine"] != review["engine"]
        or original["candidates"] != review["candidates"]
    ):
        raise ValueError("Comparison changed the search")
    for x, y in zip(original["rows"], review["rows"], strict=True):
        for k in ("ply", "cp", "played", "cost", "own", "white", "stm", "opp", "v2", "v4", "v6"):
            if x[k] != y[k]:
                raise ValueError("Optional model changed a grade or position")
        if x["stm"] >= 3 and (x.get("flag") != y.get("flag") or x.get("live") != y.get("live")):
            raise ValueError("Clock adjustment outside its range")


def load_reviews(mode, jobs):
    folder = ROOT / mode
    meta = check_manifest(folder, jobs)
    alternate_builds = {}
    if "policy" in meta or meta["mode"] != mode:
        raise ValueError("Unexpected model in baseline")
    if mode == "classical":
        for p in POLICIES:
            alternate = check_manifest(ROOT / (p + "-replay"), jobs)
            alternate_builds[p] = alternate["build"]
            if alternate["source"] != meta["build"] or alternate["policy"] != p:
                raise ValueError("Wrong recorded-search source")
    games = []
    cached_ms = {p: [] for p in POLICIES}
    rows = []
    human = []
    clock_changes = 0
    for job in jobs:
        name = job["id"] + ".json"
        source = folder / name
        r = read(source)
        turns, actions = checked_rows(job, r)
        games.append(r)
        rows.extend(turns)
        if mode != "classical":
            continue
        label = read(folder / "labels" / name)
        deep = read(folder / "depth12" / name)
        if (
            label["digest"] != digest(source)
            or deep["digest"] != label["digest"]
            or len(label["rows"]) != len(actions)
        ):
            raise ValueError("Changed label input")
        variants = {p: read(ROOT / (p + "-replay") / name) for p in POLICIES}
        for policy, review in variants.items():
            same_search(r, review)
            if {i for i, row in enumerate(review["rows"]) if row.get("moves")} != {
                a["ply"] for a in actions
            }:
                raise ValueError("Wrong positions received move predictions")
            cached_ms[policy].append(review["elapsed"])
        for i, before in enumerate(r["rows"]):
            clocks = {
                (v["rows"][i].get("flag"), v["rows"][i].get("live")) for v in variants.values()
            }
            if len(clocks) != 1:
                raise ValueError("Move policy affected flag risk")
            flag, live = clocks.pop()
            if i and not (
                flag is not None and live is not None and 0 <= flag <= 1 and 0 <= live <= 1
            ):
                raise ValueError("Invalid live forecast")
            clock_changes += int(flag != before.get("flag"))
        for pos, truth, alternate in zip(actions, label["rows"], deep["rows"], strict=True):
            if any(truth[k] != v or alternate[k] != v for k, v in pos.items()):
                raise ValueError("Different candidate list")
            truth["deeper"] = alternate["target"]
            truth["legal"] = alternate["legal"]
            np.testing.assert_allclose(
                truth["maia"], [truth["legal"][m] for m, _ in pos["moves"]], atol=1e-9
            )
            for p, v in variants.items():
                prediction = v["rows"][pos["ply"]]
                pred = prediction.get("moves", [])
                probs = {c["uci"]: c["probability"] for c in pred}
                if (
                    len(probs) != len(pos["moves"])
                    or len(pred) != len(probs)
                    or list(probs.values()) != sorted(probs.values(), reverse=True)
                    or abs(sum(probs.values()) - 1) > 1e-7
                ):
                    raise ValueError(f"Missing {p} policy in {name} at ply {pos['ply']}")
                truth[p + "_weights"] = [probs[m] for m, _ in pos["moves"]]
                truth[p + "_risk"] = prediction["risk"]
            human.append(truth)
    frame = pl.DataFrame(rows, infer_schema_length=None)
    timing = np.array([t for game in games for t in game["timing"]])
    sessions = [read(p) for p in sorted(folder.glob("session-*.json"))]
    stats = summarize_frame(frame)
    for k in (1, 20):
        want = sum((row["own"] == (k == 20)) for g in games for row in g["rows"])
        if k == 1:
            want += len(games)
        if int((timing[:, 0] == k).sum()) != want:
            raise ValueError("Unexpected search budget")
    stats.update(
        manifest=meta,
        tagged_games=sum(j["tagged"] for j in jobs),
        reviewed_white=sum(j["white"] for j in jobs),
        windows=[
            compare(
                chunk,
                chunk["y"].to_numpy(),
                chunk["v6"].to_numpy(),
                chunk["played"].to_numpy(),
                1 / chunk["n"].to_numpy(),
            )
            for chunk in frame.sort("window").partition_by("window", maintain_order=True)
        ],
        sessions=sessions,
        plies=sum(j["plies"] for j in jobs),
        stages=stage_summary(frame),
        clock_changes=clock_changes,
        latency_ms=dict(
            single=duration(timing[timing[:, 0] == 1, 1]),
            multi=duration(timing[timing[:, 0] == 20, 1]),
            game=duration([g["elapsed"] for g in games]),
            first_risk=duration([g["first"] for g in games if "first" in g]),
        ),
    )
    if human:
        stats["alternate_builds"] = alternate_builds
        stats["cached_replay_ms"] = {p: duration(times) for p, times in cached_ms.items()}
    return frame, stats, human


def legal_coverage(rows):
    # A separate Lc0 reference is free to rank moves that Stockfish omitted.
    recalls = []
    for r in rows:
        q = r["legal"]
        if abs(sum(q.values()) - 1) > 1e-7 or r["played"] not in q:
            raise ValueError("Invalid all-legal reference")
        moves = {m for m, _ in r["moves"]}
        ranked = sorted(q, key=q.get, reverse=True)
        recalls.append(
            (
                r["played"] in moves,
                ranked[0] in moves,
                r["played"] == ranked[0],
                r["played"] in ranked[:3],
                sum(q[m] for m in moves),
                r["played"] == r["moves"][0][0],
                r["played"] in [m for m, _ in r["moves"][:3]],
            )
        )
    covered, top, match, three, mass, engine, engine3 = np.asarray(recalls).T
    return dict(
        mean_searched_mass=mass.mean(),
        top_choice_omitted=int((1 - top).sum()),
        top1=match.mean(),
        top3=three.mean(),
        correct_outside_search=int(((1 - covered) * match).sum()),
        stockfish_top1=engine.mean(),
        stockfish_top3=engine3.mean(),
    )


def human_metrics(rows):
    pos, moves = build(rows)
    y = np.zeros((len(rows), 20, 3))
    extra = {p: np.zeros((len(rows), 20)) for p in POLICIES}
    for i, r in enumerate(rows):
        n = len(r["moves"])
        y[i, :n, 0] = 1
        y[i, :n, 1] = r["maia"]
        y[i, :n, 2] = [m == r["played"] for m, _ in r["moves"]]
        for p in POLICIES:
            extra[p][i, :n] = r[p + "_weights"]
    choices, risks = controls("classical", y, pos, moves)
    np.testing.assert_allclose(risks["compact"], [r["risk"] for r in rows], atol=1e-9, rtol=0)
    target = (pos["drop"].to_numpy() > 0.05).astype(float)
    deeper = (pos["deep_drop"].to_numpy() > 0.05).astype(float)
    covered = y[:, :, 2].sum(axis=1) > 0
    names = np.array(pos["site"])
    out = dict(
        n=len(rows),
        games=pos["site"].n_unique(),
        covered=int(covered.sum()),
        mistakes=int(target.sum()),
        mistakes_d12=int(deeper.sum()),
        judge_disagreements=int((target != deeper).sum()),
        all_legal=legal_coverage(rows),
        lc0_maia=summarize(choices["maia"], y),
        maia_mean_tv=np.mean(np.abs(choices["maia"] - extra["maia"]).sum(axis=1) / 2),
    )
    q = {"original": choices["compact"], **extra}
    pred = {
        "original": risks["compact"],
        **{p: np.asarray([r[p + "_risk"] for r in rows]) for p in POLICIES},
    }
    metrics = {}
    for p in q:
        if (
            not np.isfinite(q[p]).all()
            or (q[p] < 0).any()
            or not np.all((pred[p] >= 0) & (pred[p] <= 1))
        ):
            raise ValueError("Invalid policy")
        out[p] = summarize(q[p], y) | dict(
            risk_loss=losses(target, pred[p]).mean(),
            risk_brier=((target - pred[p]) ** 2).mean(),
            risk_mean=pred[p].mean(),
            risk_loss_d12=losses(deeper, pred[p]).mean(),
            risk_brier_d12=((deeper - pred[p]) ** 2).mean(),
            risk_worst_pp=max_calibration_error(reliability(target, pred[p])),
        )
        metrics[p] = move_arrays(q[p], y) | dict(
            risk_loss=losses(target, pred[p]),
            risk_brier=(target - pred[p]) ** 2,
            risk_loss_d12=losses(deeper, pred[p]),
            risk_brier_d12=(deeper - pred[p]) ** 2,
        )
    phases = np.array([r["ply"] for r in rows])
    clocks = np.array([r["stm_clock"] for r in rows])
    out["slices"] = {}
    for key, mask in [
        ("through_move_10", phases < 20),
        ("moves_11_to_30", (phases >= 20) & (phases < 60)),
        ("later", phases >= 60),
        ("under_10s", clocks < 10),
    ]:
        if mask.any():
            out["slices"][key] = dict(
                n=int(mask.sum()),
                games=len(np.unique(names[mask])),
                top1={k: v["top1"][mask].mean() for k, v in metrics.items()},
                human_to_maia=clustered(
                    names[mask], (metrics["maia"]["top1"] - metrics["human"]["top1"])[mask]
                ),
            )
    for a, b in [("original", "human"), ("original", "maia"), ("human", "maia")]:
        out[a + "_to_" + b] = {
            k: clustered(names[covered] if k == "covered_nll" else names, metrics[b][k] - v)
            for k, v in metrics[a].items()
        }
    return out


def matched(f, sub):
    take = f.filter(pl.col("site").is_in(sub["site"].unique().implode()))
    keys = ["site", "ply", "own", "y", "stm", "n"]
    if not take.select(keys).equals(sub.select(keys)):
        raise ValueError("Unmatched evaluation sample")
    y = take["y"].to_numpy()
    return {
        a + "_classical_to_" + b + "_nnue": compare(take, y, take[a].to_numpy(), sub[b].to_numpy())
        for a, b in [("v6", "v6"), ("played", "played"), ("played", "v6")]
    }


def check_source(jobs):
    for path, value in read(Path("docs/v61-freeze.json"))["files"].items():
        if digest(Path(path)) != value:
            raise ValueError(f"Changed baseline {path}")
    ids = {g["site"] for g in jobs}
    checked_counts = dict(v5=0, v61=0, clock=0)
    for i in range(WINDOWS):
        older = ROOT.parent / "v5" / "raw" / f"{MONTH}-{i}.jsonl"
        roster = [json.loads(line)["site"] for line in older.read_text().splitlines()]
        if not ids.isdisjoint(roster):
            raise ValueError("Previously seen game")
        checked_counts["v5"] += len(roster)
        for label, path in [
            ("v61", ROOT.parent / "v61" / "broad" / f"{MONTH}-{i}.games.parquet"),
            ("clock", ROOT / "clock" / f"{MONTH}-{i}-extra.games.parquet"),
        ]:
            prior = pl.read_parquet(path, columns=["site"])["site"]
            if not ids.isdisjoint(prior):
                raise ValueError("Repeated game")
            checked_counts[label] += len(prior)
    if checked_counts != dict(v5=2000, v61=4000, clock=24000):
        raise ValueError("Incomplete exclusion roster")
    return checked_counts


def exports():
    files = list(Path("app/src/model").glob("human*.json")) + list(
        Path("app/src/model").glob("maiaRisk*.json")
    )
    files.append(Path("app/src/model/modelClockV62.json"))
    hashes = {str(p): digest(p) for p in sorted(files) if "Goldens" not in p.name}
    if (
        hashes["app/src/model/modelClockV62.json"]
        != read(Path("docs/v62-clock.json"))["selection"]["sha256"]
    ):
        raise ValueError("Different clock model")
    return hashes


def main():
    jobs = sample(16)
    exclusions = check_source(jobs)
    f, classic, human = load_reviews("classical", jobs)
    sub, nnue, _ = load_reviews("nnue", sample(2))
    out = dict(
        excluded=exclusions,
        assets=exports(),
        classical=classic,
        nnue=nnue,
        matched=matched(f, sub),
        policy=human_metrics(human),
        protocol=digest(Path("docs/v62-protocol.md")),
    )
    REPORT.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    print(len(f), len(sub), len(human))


if __name__ == "__main__":
    main()
