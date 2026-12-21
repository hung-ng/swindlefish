"""Reproduce the v6.1 move comparison and score one-decision-per-game JSONL files."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import chess
import numpy as np
from classical_v6 import FOLDER
from compact_reports import write_report
from fit_mistake import build, combine, diagnostics, records
from fit_v5 import classifier
from policy_v61 import (
    OUT,
    SETTINGS,
    auxiliary,
    fit_prior,
    load_policy,
    move_arrays,
    packed,
    predict,
    prepare_cache,
    prepare_rows,
    raw_records,
    summarize,
    train_policy,
    trial,
    with_prior,
)
from sample_v6 import ROOT, WINDOWS
from scipy.special import expit
from validate_v5 import compare

from swindlefish.engines.maia import MaiaPool, nearest_maia_rating
from swindlefish.winprob.mistake import DETAIL, MASS
from swindlefish.winprob.policy_v61 import WEIGHTS
from swindlefish.winprob.v5 import evaluate
from swindlefish.winprob.v6 import calibrate_logit, probability


def fill_teacher(rows):
    with MaiaPool() as pool:
        for r in rows:
            if r.get("maia") and sum(r["maia"]) > 0:
                continue
            board = chess.Board(r["fen"])
            prior = pool.policy(board, nearest_maia_rating(int(r["stm_rating"])))
            if set(prior) != set(board.legal_moves):
                raise ValueError("Incomplete Maia policy")
            r["maia"] = [prior[board.parse_uci(uci)] for uci, _ in r["moves"]]


def wasm():
    raw = [
        json.loads(line)
        for i in range(WINDOWS)
        for line in (ROOT / f"wasm-{i}.jsonl").read_text().splitlines()
    ]
    source = []
    for r, x in zip(records("test12"), raw, strict=True):
        if r["site"] != x["site"] or r["fen"] != x["fen"]:
            raise ValueError("Different WASM position")
        source.append(r | x)
        del source[-1]["maia"]
    fill_teacher(source)
    (OUT / "wasm.jsonl").write_text("".join(json.dumps(r) + "\n" for r in source))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_games(rows, seen):
    ids = [row["site"] for row in rows]
    if not ids or len(ids) != len(set(ids)) or not seen.isdisjoint(ids):
        raise ValueError("Missing, repeated or previously seen game")
    return set(ids)


def v6_bundle(mode, depth7=False):
    model = FOLDER / "models.json" if mode == "classical" else ROOT / "risk-models.json"
    scale = FOLDER / "scale.json" if mode == "classical" else ROOT / "risk-calibration.json"
    c = json.loads(scale.read_text())
    return json.loads(model.read_text()), c if mode == "classical" else c[
        "cal" if depth7 else "cal12"
    ]


def controls(mode, y, pos, moves, depth7=False):
    model, scale = v6_bundle(mode, depth7)
    valid = y[:, :, 0] > 0
    risks = {}
    choices = {}
    for name in ("compact", "human", "maia"):
        q = np.zeros(valid.shape, dtype=float)
        probs = (
            moves["maia"].to_numpy()
            if name == "maia"
            else expit(evaluate(model[name + "_policy"], moves))
        )
        q[valid] = probs
        choices[name] = q / q.sum(axis=1, keepdims=True)
        h = combine(pos, moves, probs)
        risks[name] = probability(evaluate(model[name], h), scale[name])
    risks["count"] = probability(evaluate(model["count"], pos), scale["count"])
    return choices, risks


def cross_fit(x, y, setting, prior, mode):
    """Keep every human label out of the corresponding downstream risk features."""
    if prior:
        x = with_prior(x, prior)
    if mode == "classical":
        train_x, train_y = x, y
    else:
        train_x, train_y = packed("train", "classical")
        for a, b in zip(raw_records("train", "classical"), raw_records("train", mode), strict=True):
            if a["site"] != b["site"] or a["fen"] != b["fen"]:
                raise ValueError("Training variants differ")
        if prior:
            train_x = with_prior(train_x, prior)
    pred = np.zeros(y.shape[:2], dtype=float)
    split = np.arange(len(x)) % 2
    for i in range(2):
        take = split == i
        model = train_policy(train_x[~take], train_y[~take], **setting)
        pred[take] = predict(model, x[take], y[take, :, 0] > 0)
    return pred


def risk_features(rows, y, q):
    pos, moves = build(rows)
    if not np.array_equal(pos["n"].to_numpy(), y[:, :, 0].sum(axis=1)):
        raise ValueError("Misaligned candidates")
    return combine(pos, moves, q[y[:, :, 0] > 0])


def fit_risk(selected, mode):
    model = load_policy(OUT / "policy.json")
    x, y = packed("train", mode)
    q = cross_fit(x, y, SETTINGS[selected], model.get("prior"), mode)
    frame = risk_features(raw_records("train", mode), y, q)
    if frame["site"].n_unique() != len(frame):
        raise ValueError("One decision per training game required")
    target = frame["drop"].to_numpy() > 0.05
    tree = classifier(frame, DETAIL + MASS, target, 90, 15, {"safe_mass": -1, "stm_clock": -1}, 85)
    x, y = packed("cal12", mode)
    q = predict(model, x, y[:, :, 0] > 0)
    f = risk_features(raw_records("cal12", mode), y, q)
    cal = calibrate_logit(evaluate(tree, f), f["drop"].to_numpy() > 0.05, penalty=8)
    dest = OUT / f"risk-{mode}.json"
    dest.write_text(json.dumps(dict(tree=tree, scale=cal), separators=(",", ":"), allow_nan=False))
    return digest(dest)


def fit():
    seen = set((OUT / "seen.txt").read_text().splitlines())
    classical = check_games(list(raw_records("cal12")), seen)
    if check_games(list(raw_records("cal12", "nnue")), seen) != classical:
        raise ValueError("Unmatched validation games")
    trial()
    results = json.loads((OUT / "trials.json").read_text())
    selected = min(results, key=lambda k: results[k][0]["covered_nll"])
    print("September selection", selected, flush=True)
    candidate = OUT / "policy.json"
    candidate.write_bytes((OUT / f"{selected}.json").read_bytes())
    lock = dict(selected=selected, policy=digest(candidate))
    for mode in ("classical", "nnue"):
        lock[mode] = fit_risk(selected, mode)
    (OUT / "freeze.json").write_text(json.dumps(lock, indent=2) + "\n")


def paired(before, after):
    d = np.asarray(after, dtype=float) - np.asarray(before, dtype=float)
    if len(d) < 2:
        return dict(delta=float(d[0]) if len(d) else None, ci=None)
    mean = d.mean()
    margin = 1.96 * d.std(ddof=1) / np.sqrt(len(d))
    return dict(delta=mean, ci=[mean - margin, mean + margin])


def metric_comparison(q, y):
    candidate = move_arrays(q["candidate"], y)
    out = {}
    for name, probs in q.items():
        values = move_arrays(probs, y)
        out[name] = summarize(probs, y)
        if name != "candidate":
            out[name]["candidate_minus_reference"] = {
                k: paired(v, candidate[k]) for k, v in values.items()
            }
    return out


def evaluate_file(rows, mode, *, explore=False, calibration=None):
    lock = json.loads((OUT / "freeze.json").read_text())
    if lock["policy"] != digest(OUT / "policy.json") or lock[mode] != digest(
        OUT / f"risk-{mode}.json"
    ):
        raise ValueError("Candidate changed")
    seen = set((OUT / "seen.txt").read_text().splitlines())
    seen.update(r["site"] for r in records("cal"))
    if not explore and calibration is None:
        seen.update(r["site"] for r in records("test"))
    check_games(rows, seen)
    fill_teacher(rows)
    policy = load_policy(OUT / "policy.json")
    x, y = prepare_rows(rows, policy["counts"])
    pos, moves = build(rows)
    q, risks = controls(mode, y, pos, moves, depth7=calibration is not None)
    valid = y[:, :, 0] > 0
    q["candidate"] = predict(policy, x, valid)
    bundle = json.loads((OUT / f"risk-{mode}.json").read_text())
    f = combine(pos, moves, q["candidate"][valid])
    scale = bundle["scale"] if calibration is None else calibration
    risks["candidate"] = probability(evaluate(bundle["tree"], f), scale)
    if explore:
        for name in SETTINGS:
            q[name] = predict(load_policy(OUT / f"{name}.json"), x, valid)
    results = dict(
        n=len(rows),
        mode=mode,
        lock=lock,
        search_coverage=float(y[:, :, 2].sum() / len(rows)),
        top20_maia_mass=float(y[:, :, 1].mean(axis=0).sum()),
        stockfish_top1=float(y[:, 0, 2].mean()),
        choices=metric_comparison(q, y),
    )
    if "deep_drop" in f and f["deep_drop"].null_count():
        raise ValueError("Partially missing second labels")
    for label in ("drop", "deep_drop"):
        if label not in f:
            continue
        actual = (pos[label].to_numpy() > 0.05).astype(float)
        scores = {k: compare(pos, actual, risks["compact"], p) for k, p in risks.items()}
        if np.unique(actual).size == 2 and len(actual) >= 5:
            for name, p in risks.items():
                scores[name].update(diagnostics(actual, p))
        scores["vs_maia"] = compare(pos, actual, risks["maia"], risks["candidate"])
        scores["vs_human"] = compare(pos, actual, risks["human"], risks["candidate"])
        scores["vs_count"] = compare(pos, actual, risks["count"], risks["candidate"])
        results[label] = scores
    subgroups = {}
    for key, mask in [
        ("opening", pos["ply"] <= 10),
        ("late", pos["ply"] >= 60),
        ("under10", pos["stm_clock"] <= 10),
        ("lower", pos["stm_rating"] < 1400),
        ("higher", pos["stm_rating"] >= 2000),
    ]:
        take = mask.to_numpy()
        if take.sum() >= 30:
            subgroups[key] = dict(
                n=int(take.sum()),
                **{k: summarize(q[k][take], y[take]) for k in ("compact", "candidate", "maia")},
            )
    results["groups"] = subgroups
    return results


def test_holdout():
    wasm()
    out = {}
    for mode in ("classical", "nnue"):
        out[mode] = evaluate_file(list(raw_records("test12", mode)), mode, explore=True)
    out["trials"] = json.loads((OUT / "trials.json").read_text())
    out["prior"] = {
        k: v for k, v in json.loads((OUT / "prior.json").read_text()).items() if k != "counts"
    }
    (OUT / "results.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


def replicate():
    """Repeat on October games outside the depth-12 sample using depth-7 NNUE."""
    cal = list(records("cal"))
    seen = set((OUT / "seen.txt").read_text().splitlines())
    seen.update(check_games(cal, seen))
    seen.update(check_games(list(records("test12")), seen))
    rows = [r for r in records("test") if r["site"] not in seen]
    if len(cal) != 2560 or len(rows) != 2400:
        raise ValueError("Unexpected size of depth-7 replication")
    check_games(rows, seen)
    bundle = json.loads((OUT / "risk-nnue.json").read_text())
    model = load_policy(OUT / "policy.json")
    x, y = prepare_rows(cal, model["counts"])
    q = predict(model, x, y[:, :, 0] > 0)
    f = risk_features(cal, y, q)
    scale = calibrate_logit(evaluate(bundle["tree"], f), f["drop"].to_numpy() > 0.05, penalty=8)
    report = evaluate_file(rows, "nnue", calibration=scale)
    report["calibration"] = scale
    (OUT / "replication.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


def prepare():
    fit_prior()
    for mode in ["classical", "nnue"]:
        for split in ["cal12", "train"]:
            prepare_cache(split, mode)
    auxiliary()


def export():
    """Publish only learned weights and aggregate comparisons in the checkout."""
    candidate = OUT / "policy.json"
    report = json.loads((OUT / "results.json").read_text())
    report["additional_nnue7"] = json.loads((OUT / "replication.json").read_text())
    lock = json.loads((OUT / "freeze.json").read_text())
    if (
        any(report[mode]["lock"] != lock for mode in ("classical", "nnue", "additional_nnue7"))
        or digest(candidate) != lock["policy"]
    ):
        raise ValueError("The measurements and export belong to different fits")
    pos, moves = build(raw_records("cal12"))
    _, y = packed("cal12", "classical")
    choices, _ = controls("classical", y, pos, moves)
    report["validation_references"] = {k: summarize(q, y) for k, q in choices.items()}
    WEIGHTS.write_bytes(candidate.read_bytes())
    write_report(Path("docs/v61-policy-results.json"), report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage", choices=["prepare", "fit", "test", "replicate", "evaluate", "export"]
    )
    parser.add_argument("--input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--mode", choices=["classical", "nnue"], default="classical")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.stage == "evaluate":
        if not args.input or not args.output:
            parser.error("Specify --input and --output")
        if args.output.exists():
            raise FileExistsError(args.output)
        rows = [json.loads(line) for line in args.input.read_text().splitlines()]
        for row in rows:
            row.setdefault("deeper", None)
        result = evaluate_file(rows, args.mode)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    else:
        {
            "prepare": prepare,
            "fit": fit,
            "test": test_holdout,
            "replicate": replicate,
            "export": export,
        }[args.stage]()


if __name__ == "__main__":
    main()
