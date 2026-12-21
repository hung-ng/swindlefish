"""Train a compact move policy and estimate pre-move error risk in a separate model."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import polars as pl
from fit_v5 import classifier
from mistake_rows import SOURCE, SPLITS
from sample_v6 import ROOT, WINDOWS
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from validate_v5 import compare

from swindlefish.winprob.mistake import BASE, CHOICE, DETAIL, MASS, NARROW, features, summary, value
from swindlefish.winprob.trees import export_model
from swindlefish.winprob.v5 import evaluate, matrix
from swindlefish.winprob.v6 import calibrate_logit, probability

OUTPUT = Path("app/src/model/modelMistake.json")
NATIVE = ROOT / "native-risk.json"


def records(split):
    months, count = SPLITS[split]
    for m in months:
        for i in range(WINDOWS):
            path = SOURCE / f"{split}-{m}-{i}.jsonl"
            data = path.read_text().splitlines()
            if len(data) != count:
                raise ValueError(path)
            for line in data:
                yield json.loads(line)


def build(raw):
    pos = []
    moves = []
    for i, r in enumerate(raw):
        row, choices = features(r["fen"], r["moves"], r)
        before, after = r["target"]
        row.update(site=r["site"], n=len(choices), drop=value(before) - value(after))
        if r["deeper"]:
            a, b = r["deeper"]
            row["deep_drop"] = value(a) - value(b)
        # Targets and teacher values have their own columns. They never enter
        # the feature matrix used to predict an unseen player's move.
        for c, (uci, _), prob in zip(choices, r["moves"], r["maia"], strict=True):
            c.update(position=i, maia=prob, chosen=int(uci == r["played"]))
            moves.append(c)
        pos.append(row)
    return pl.DataFrame(pos, infer_schema_length=None), pl.DataFrame(
        moves, infer_schema_length=None
    )


def prepare(split):
    return build(records(split))


def policy(f, weight=0.75):
    # Fit a binary classifier on a soft label via two complementary row weights.
    # This also learns from positions where the human move fell outside the top 20.
    x = matrix(f, CHOICE)
    t = weight * f["maia"].to_numpy() + (1 - weight) * f["chosen"].to_numpy()
    model = HistGradientBoostingClassifier(
        max_iter=110,
        learning_rate=0.095,
        max_leaf_nodes=31,
        min_samples_leaf=130,
        l2_regularization=3,
        early_stopping=False,
        random_state=61,
    )
    model.fit(
        np.concatenate([x, x]),
        np.r_[np.ones(len(x)), np.zeros(len(x))],
        sample_weight=np.r_[t, 1 - t],
    )
    return export_model(model, CHOICE, digits=10)


def combine(pos, moves, predictions):
    drops = moves["loss"].to_numpy()
    start = 0
    out = []
    for length in pos["n"]:
        end = start + length
        out.append(summary(drops[start:end].tolist(), predictions[start:end].tolist()))
        start = end
    if start != len(moves):
        raise ValueError("Incomplete choices")
    return pos.hstack(pl.DataFrame(out))


def cross_fit(moves, weight):
    predictions = np.empty(len(moves))
    # Whole decisions stay together. A different game supplies every policy fit.
    split = moves["position"].to_numpy() % 2
    for i in range(2):
        mask = split == i
        model = policy(moves.filter(~mask), weight)
        predictions[mask] = expit(evaluate(model, moves.filter(mask)))
    return predictions


def learn(pos, moves):
    target = pos["drop"].to_numpy() > 0.05
    out = {}
    for label, names in [("base", BASE), ("count", NARROW), ("board", DETAIL)]:
        out[label] = classifier(pos, names, target, 75, 15, {"stm_clock": -1}, 85)
    for label, w in [("maia", None), ("human", 0.0), ("compact", 0.75)]:
        probabilities = moves["maia"].to_numpy() if w is None else cross_fit(moves, w)
        rows = combine(pos, moves, probabilities)
        out[label] = classifier(
            rows, DETAIL + MASS, target, 90, 15, {"safe_mass": -1, "stm_clock": -1}, 85
        )
        if w is not None:
            out[label + "_policy"] = policy(moves, w)
    return out


def logits(models, pos, moves):
    out = {}
    for k in ("base", "count", "board", "maia", "human", "compact"):
        frame = pos
        if k + "_policy" in models:
            frame = combine(pos, moves, expit(evaluate(models[k + "_policy"], moves)))
        if k == "maia":
            frame = combine(pos, moves, moves["maia"].to_numpy())
        out[k] = evaluate(models[k], frame)
    return out


def calibrate(models, pos, moves):
    return {
        k: calibrate_logit(z, pos["drop"].to_numpy() > 0.05, penalty=8)
        for k, z in logits(models, pos, moves).items()
    }


def diagnostics(y, q):
    bands = []
    for idx in np.array_split(np.argsort(q, kind="stable"), 5):
        bands.append([len(idx), q[idx].mean(), y[idx].mean()])
    return dict(
        brier=np.mean((q - y) ** 2),
        auc=roc_auc_score(y, q),
        average_precision=average_precision_score(y, q),
        observed=y.mean(),
        predicted=q.mean(),
        quintiles=bands,
    )


def compare_models(pos, probabilities, target):
    y = (pos[target].to_numpy() > 0.05).astype(float)
    ref = probabilities["count"]
    out = {k: compare(pos, y, ref, q) | diagnostics(y, q) for k, q in probabilities.items()}
    for other in ("base", "board", "human", "maia"):
        out["compact_vs_" + other] = compare(pos, y, probabilities[other], probabilities["compact"])
    for name, cond in [
        ("under10", pos["stm_clock"] <= 10),
        ("low_skill", pos["stm_rating"] < 1400),
        ("high_skill", pos["stm_rating"] >= 2000),
        ("opening", pos["ply"] <= 10),
        ("late", pos["ply"] >= 60),
    ]:
        mask = cond.to_numpy()
        if mask.sum() >= 20:
            out[name] = compare(
                pos.filter(cond), y[mask], ref[mask], probabilities["compact"][mask]
            )
    return out


def policy_metrics(models, pos, moves):
    """Report coverage and top choices over all decisions, including moves outside the search."""
    chosen = moves["chosen"].to_numpy()
    start = np.r_[0, pos["n"].to_numpy().cumsum()]
    estimates = {"stockfish": -moves["rank"].to_numpy(), "maia": moves["maia"].to_numpy()}
    for name in ("human", "compact"):
        estimates[name] = expit(evaluate(models[name + "_policy"], moves))
    out = dict(
        coverage=float(chosen.sum() / len(pos)),
        mean_maia_mass=float(moves["maia"].sum() / len(pos)),
        median_ply=float(pos["ply"].median()),
    )
    for k, pred in estimates.items():
        picks = [
            lo + int(np.argmax(pred[lo:hi])) for lo, hi in zip(start[:-1], start[1:], strict=True)
        ]
        out[k] = float(chosen[picks].mean())
    return out


def aligned_subset(split):
    shallow = {g["site"]: g for g in records(split)}
    seen = set()
    for deep in records(split + "12"):
        site = deep["site"]
        if site in seen or site not in shallow:
            raise ValueError("Unmatched depth sample")
        seen.add(site)
        record = shallow[site]
        if any(record[k] != deep[k] for k in ("fen", "played", "target", "ply")):
            raise ValueError("Position or label changed across searches")
        yield record


def save_app(models, scale, out):
    bundle = dict(
        policy=models["compact_policy"], risk=models["compact"], calibration=scale["compact"]
    )
    out.write_text(json.dumps(bundle, separators=(",", ":"), allow_nan=False))
    return hashlib.sha256(out.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["pilot", "fit", "calibrate", "test"])
    args = parser.parse_args()
    cache = ROOT / "risk-models.json"
    if args.stage == "pilot":
        files = sorted(SOURCE.glob("train-*.jsonl"))[:6]
        rows = [json.loads(line) for p in files for line in p.read_text().splitlines()]
        pos, moves = build(rows)
        models = learn(pos, moves)
        save_app(models, calibrate(models, pos, moves), ROOT / "risk-pilot.json")
        return
    if args.stage == "fit":
        pos, moves = prepare("train")
        if pos["site"].n_unique() != len(pos):
            raise ValueError("Repeated training game")
        models = learn(pos, moves)
        cache.write_text(json.dumps(models, allow_nan=False, separators=(",", ":")))
        print("training positions and candidates", len(pos), len(moves), flush=True)
        return
    models = json.loads(cache.read_text())
    cal_path = ROOT / "risk-calibration.json"
    if args.stage == "calibrate":
        weights = {k: calibrate(models, *prepare(k)) for k in ["cal", "cal12"]}
        weights["sha256"] = save_app(models, weights["cal12"], NATIVE)
        cal_path.write_text(json.dumps(weights, indent=2))
        return
    weights = json.loads(cal_path.read_text())
    if weights["sha256"] != hashlib.sha256(NATIVE.read_bytes()).hexdigest():
        raise ValueError("Native candidate mismatch")
    seen = set()
    out = dict(sha256=weights["sha256"])
    for k in ["train", "cal", "test", "chess"]:
        games = [g["site"] for g in records(k)]
        if len(set(games)) != len(games) or not seen.isdisjoint(games):
            raise ValueError("Repeated game")
        seen.update(games)
        out[k + "_games"] = len(games)
        if k != "train":
            list(aligned_subset(k))
    if {g["site"] for g in records("chess_mixed")} != {g["site"] for g in records("chess")}:
        raise ValueError("Chess.com samples differ")
    list(aligned_subset("chess_mixed"))
    for split in ["test", "test12", "chess", "chess12", "chess_mixed", "chess_mixed12"]:
        pos, moves = prepare(split)
        scale = weights["cal12" if split.endswith("12") else "cal"]
        pred = {k: probability(z, scale[k]) for k, z in logits(models, pos, moves).items()}
        out[split] = compare_models(pos, pred, "drop")
        out[split]["policy"] = policy_metrics(models, pos, moves)
        if split.endswith("12"):
            out[split + "_deeper_labels"] = compare_models(pos, pred, "deep_drop")
            earlier, choices = build(aligned_subset(split[:-2]))
            z = logits(models, earlier, choices)["compact"]
            q = probability(z, weights["cal"]["compact"])
            y = (pos["drop"].to_numpy() > 0.05).astype(float)
            out[split + "_vs_matched7"] = compare(pos, y, q, pred["compact"])
            out[split + "_label_change"] = np.mean(
                (pos["deep_drop"].to_numpy() > 0.05) != (pos["drop"].to_numpy() > 0.05)
            )
    (ROOT / "mistake-results.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
