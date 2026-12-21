"""Compare full browser policies against Lc0 and the moves people played."""

from __future__ import annotations

import argparse
import gzip
import json
import math
import subprocess
from pathlib import Path
from tempfile import TemporaryFile

import numpy as np
from maia_v62 import ROOT, files, inputs, sha

from swindlefish.engines.maia import nearest_maia_rating


def matched(rows, results):
    """Both variants must predict every legal move on every requested position."""
    expected = {(i, b) for i, r in enumerate(rows) for b in {1500, nearest_maia_rating(r["elo"])}}
    actual = {}
    for result in results:
        i, band = key = (result["id"], result["band"])
        if key in actual or key not in expected:
            raise ValueError(f"Unexpected or repeated result {key}")
        p = result["policy"]
        if p.keys() != rows[i]["policy"].keys():
            raise ValueError(f"Wrong legal moves at {key}")
        if not all(v >= 0 for v in p.values()) or not math.isclose(
            sum(p.values()), 1, abs_tol=1e-6
        ):
            raise ValueError(f"Invalid policy at {key}")
        actual[i, band] = p
    if actual.keys() != expected:
        raise ValueError("Missing browser result")
    return actual


def parity(pairs):
    differences, tv, top = [], [], 0
    for browser, other in pairs:
        if browser.keys() != other.keys():
            raise ValueError("Different legal move sets")
        errors = [abs(p - other[move]) for move, p in browser.items()]
        differences.extend(errors)
        tv.append(sum(errors) / 2)
        top += max(browser, key=browser.get) == max(other, key=other.get)
    return dict(
        positions=len(tv),
        moves=len(differences),
        top_matches=top,
        mean_tv=float(np.mean(tv)),
        max_tv=max(tv),
        mean_abs_error=float(np.mean(differences)),
        max_abs_error=max(differences),
    )


def score(p, played):
    return [
        int(max(p, key=p.get) == played),
        -math.log(max(1e-15, p[played])),
        1 + sum(x * x for x in p.values()) - 2 * p[played],
    ]


def quality(rows, policies):
    scores = np.array(
        [
            [score(policies[i, b], r["played"]) for b in [1500, nearest_maia_rating(r["elo"])]]
            for i, r in enumerate(rows)
            if r["played"]
        ]
    )
    delta = scores[:, 1] - scores[:, 0]
    half = 1.96 * delta.std(axis=0, ddof=1) / math.sqrt(len(scores))
    return dict(
        games=len(scores),
        metrics=["top1", "log_loss_nats", "multiclass_brier"],
        fixed=scores[:, 0].mean(axis=0).tolist(),
        nearest=scores[:, 1].mean(axis=0).tolist(),
        delta=delta.mean(axis=0).tolist(),
        paired_ci95=np.array([delta.mean(axis=0) - half, delta.mean(axis=0) + half]).T.tolist(),
    )


def native(rows, policies):
    """Optional cross-check against native ONNX Runtime on identical JS input planes."""
    import onnxruntime as ort

    config = ort.SessionOptions()
    config.intra_op_num_threads = config.inter_op_num_threads = 1
    band, session = None, None
    pairs = []
    with TemporaryFile(dir=ROOT) as stream:
        script = Path(__file__).with_name("maia_inputs_v62.mjs")
        subprocess.run(
            ["node", script], input=json.dumps(inputs(rows)).encode(), stdout=stream, check=True
        )
        stream.seek(0)
        for i, (row, line) in enumerate(zip(rows, stream, strict=True)):
            if (rating := nearest_maia_rating(row["elo"])) != band:
                band = rating
                session = ort.InferenceSession(
                    str(ROOT / f"maia-{band}.onnx"), config, providers=["CPUExecutionProvider"]
                )
            item = json.loads(line)
            planes = np.array(item["data"], dtype=np.float32).reshape(1, 112, 8, 8)
            logits = session.run(["/output/policy"], {"/input/planes": planes})[0][0]
            moves = item["moves"]
            selected = np.array([logits[idx] for _, idx in moves], dtype=float)
            exp = np.exp(selected - selected.max())
            other = {m: float(p) for (m, _), p in zip(moves, exp / exp.sum(), strict=True)}
            pairs.append((policies[i, band], other))
    return dict(version=ort.__version__, **parity(pairs))


def report(path, with_native):
    reference = ROOT / "reference.json"
    data = json.loads(reference.read_text())
    run = json.loads(path.read_text())
    if run["reference"] != sha(reference):
        raise ValueError("Reference changed since inference")
    sizes = {}
    for asset, _ in files(data):
        if run["inputs"]["/" + asset.name] != sha(asset):
            raise ValueError(f"Asset changed since inference: {asset}")
        raw = asset.read_bytes()
        sizes[asset.name] = [len(raw), len(gzip.compress(raw, compresslevel=6))]
    rows = data["rows"]
    policies = matched(rows, run["results"])
    pairs = [(policies[i, nearest_maia_rating(r["elo"])], r["policy"]) for i, r in enumerate(rows)]
    seen, warm = set(), []
    for x in run["results"]:
        if x["band"] in seen:
            warm.append(x["ms"])
        seen.add(x["band"])
    groups = run["groups"]
    summary = dict(
        user_agent=run["userAgent"],
        ort=run["ort"],
        lc0=data["engine"],
        loads=run["loads"],
        warm_count=len(warm),
        warm_ms_p50_p90_p99=np.percentile(warm, [50, 90, 99]).tolist(),
        replies=dict(
            groups=len(groups),
            single_ms_p50_p90=np.percentile([x["1"] for x in groups], [50, 90]).tolist(),
            batch_ms_p50_p90=np.percentile([x["20"] for x in groups], [50, 90]).tolist(),
            max_tv=max(x["maxTV"] for x in groups),
        ),
        vs_lc0=parity(pairs),
        special=parity(pair for pair, r in zip(pairs, rows, strict=True) if not r["played"]),
        october=quality(rows, policies),
        sizes_bytes_raw_gzip=sizes,
    )
    if with_native:
        summary["vs_native_ort"] = native(rows, policies)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default="browser")
    parser.add_argument("--native", action="store_true", help="Also compare native ONNX Runtime")
    args = parser.parse_args()
    if Path(args.run).name != args.run or not args.run:
        parser.error("Choose a simple run name")
    result = report(ROOT / f"{args.run}.json", args.native)
    output = json.dumps(result, indent=2)
    (ROOT / f"{args.run}-report.json").write_text(output + "\n")
    print(output)
