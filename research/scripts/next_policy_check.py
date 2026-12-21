"""Cross-check batched legal-move probabilities against reference implementations."""

import json
from types import SimpleNamespace

import chess
import numpy as np
from maia_v62 import ROOT, SPECIAL
from next_policy_clock import matrix
from next_policy_data import OUT, digest
from next_policy_models import maia2, maia3, neural, read_rows


def lc0(rows, source):
    reference = json.loads((ROOT / "reference.json").read_bytes())
    for name, expected in reference["hashes"].items():
        if name.endswith(".onnx") and digest(ROOT / name) != expected:
            raise ValueError("Wrong ONNX model")
    native = {(r["fen"], r["elo"]): r["policy"] for r in reference["rows"]}
    predictions = matrix("maia", rows, "october", source)
    worst = 0
    for row, p in zip(rows, predictions, strict=True):
        x = row["x"]
        policy = native[x["history"][-1], x["stm"]]
        if set(policy) != set(x["moves"]):
            raise ValueError("Different legal moves")
        q = np.asarray([policy[m] for m in x["moves"]])
        worst = max(worst, float(np.max(abs(q - p[: len(q)]))))
        if p.argmax() != q.argmax() or worst > 0.001:
            raise ValueError("ONNX and Lc0 disagree")
    return dict(first_matches=len(rows), max_abs_error=worst)


def uci_position(history):
    b = chess.Board(history[0])
    moves = []
    for fen in history[1:]:
        for m in list(b.legal_moves):
            b.push(m)
            if b.fen() == fen:
                moves.append(m.uci())
                break
            b.pop()
        else:
            raise ValueError("Not a consecutive board history")
    return "position fen " + history[0] + " moves " + " ".join(moves)


def reference_predictions(name, inputs):
    if name in ("blitz", "rapid"):
        from maia2.inference import inference_each, prepare

        model, *_ = maia2(name)
        setup = prepare()
        for x in inputs:
            p, _ = inference_each(model, setup, x["history"][-1], x["stm"], x["opp"])
            yield p
    else:
        from maia3.uci import Maia3UCIEngine

        model, *_ = maia3(name == "board")
        cfg = SimpleNamespace(
            elo=1500,
            temperature=0.0,
            top_p=1.0,
            multipv=3,
            history=8,
            include_time_info=False,
            device="cpu",
            use_amp=False,
            use_uci_history=name == "maia3",
        )
        engine = Maia3UCIEngine(cfg)
        engine.model = model
        for x in inputs:
            engine.cmd_position(uci_position(x["history"]))
            engine.self_elo, engine.oppo_elo = x["stm"], x["opp"]
            _, top = engine.score_moves()
            yield {r["move"].uci(): r["policy"] for r in top}


def compare(name, rows, source):
    inputs = [r["x"] for r in rows[::100]]
    saved = matrix(name, rows, "october", source)[::100]
    actual = [p[: len(x["moves"])] for x, p in zip(inputs, saved, strict=True)]
    special = [
        dict(
            history=[fen],
            moves=sorted(m.uci() for m in chess.Board(fen).legal_moves),
            stm=1750,
            opp=1200,
        )
        for fen in SPECIAL
    ]
    actual.extend(neural(special, name))
    inputs.extend(special)
    worst = 0
    ref = reference_predictions(name, inputs)
    for x, p, q in zip(inputs, actual, ref, strict=True):
        ranked = [x["moves"][i] for i in np.argsort(-p)[:3]]
        if ranked != list(q)[:3]:
            raise ValueError(f"Top three differ for {name}")
        for u in ranked:
            worst = max(worst, abs(float(p[x["moves"].index(u)]) - q[u]))
    # Maia-2's API rounds to four decimals.
    if worst > (0.00006 if name in ("blitz", "rapid") else 0.00001):
        raise ValueError("Unexpected rounding error")
    return dict(top_three_matches=len(inputs), max_abs_error=worst)


if __name__ == "__main__":
    import torch

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    rows, source = read_rows("october")
    checks = {"maia": lc0(rows, source)}
    for name in ("maia3", "board", "blitz", "rapid"):
        checks[name] = compare(name, rows, source)
    print(json.dumps(checks, indent=2))
    (OUT / "checks.json").write_text(json.dumps(checks, indent=2) + "\n")
