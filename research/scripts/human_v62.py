"""Export the frozen human policy and build cross-language checks without retraining."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path

import chess
import numpy as np
import polars as pl

from swindlefish.winprob.mistake import features, summary, value
from swindlefish.winprob.policy_v61 import BLIND_COLUMNS, WEIGHTS, inputs, load_policy, predict
from swindlefish.winprob.v5 import evaluate
from swindlefish.winprob.v6 import probability

OUT = Path("data/v62/human")
APP = Path("app/src/model")
STUDY = Path("data/v61/policy")
RISKS = {"classical": "humanRisk.json", "nnue": "humanRiskNNUE.json"}
CONTEXT = ("ply", "stm_rating", "opp_rating", "stm_clock", "opp_clock", "base_seconds", "increment")


def verified(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Frozen weights differ for {path}")
    return data


def write(path, obj):
    path.write_text(json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n")


def network(model):
    """Store the original float32 numbers, in row order, without decimal expansion."""
    values = np.concatenate([model[k].ravel() for k in ("mean", "std", "b", "v", "w")])
    return dict(
        width=len(model["v"]),
        columns=len(model["mean"]),
        data=base64.b64encode(values.astype("<f4").tobytes()).decode(),
    )


def examples():
    # Both colours, both castling directions, en passant, exposed attacks,
    # promotions, short candidate lists, checkmate, and files with doubled pawns.
    for i, (fen, first) in enumerate(
        [
            (chess.STARTING_FEN, "e2e4"),
            ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1c1"),
            ("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "e8g8"),
            ("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6"),
            ("8/8/8/8/8/2K5/kp6/8 b - - 3 75", "b2b1n"),
            ("1r5k/P7/8/8/8/8/8/K7 w - - 0 1", "a7b8q"),
            ("7k/8/4p3/8/2P2N2/8/8/K7 w - - 0 1", "f4d5"),
            ("7k/8/3q4/8/2P2N2/8/8/K7 w - - 0 1", "f4d5"),
            ("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1", "f7g7"),
            ("2k2r2/8/5p2/8/1B2P3/8/5P2/5RK1 w - - 0 1", "e4e5"),
            ("4k3/8/8/3r4/8/8/8/4K3 w - - 0 1", "e1f1"),
            ("7k/7R/8/8/8/8/8/K7 b - - 0 1", "h8h7"),
            ("3r2k1/8/2p1p3/2P1P3/1B1N4/8/8/K2R4 w - - 0 1", "d4e6"),
            ("4k3/8/8/8/1b6/8/3P4/4K3 w - - 0 1", "e1e2"),
            ("4k3/8/8/8/3Pp3/8/8/4K3 b - d3 0 1", "e4d3"),
        ]
    ):
        board = chess.Board(fen)
        if not board.is_valid() or board.legal_moves.count() < 2:
            raise ValueError(f"Bad example {fen}")
        first_move = board.parse_uci(first)
        choices = [first_move, *(m for m in board.legal_moves if m != first_move)][:20]
        moves = [
            [m.uci(), 10000 if board.gives_check(m) and m.uci() == "f7g7" else 85 - 19 * j]
            for j, m in enumerate(choices)
        ]
        if len(moves) == 2:
            moves[-1][1] = -10000
        yield dict(
            fen=fen,
            ply=board.ply(),
            moves=moves,
            stm_rating=1050 + 113 * i,
            opp_rating=1720,
            stm_clock=[0, 10, 10.5, 60][i % 4],
            opp_clock=123.75,
            base_seconds=180,
            increment=i % 3,
        )


def fixture(r, policy, risks, *, edge=False):
    position, candidates = features(r["fen"], r["moves"], r)
    x = inputs(r, policy["counts"])
    q = predict(policy, x, np.ones(len(x), dtype=bool)).astype(float).tolist()
    position.update(summary([m["loss"] for m in candidates], q))
    frame = pl.DataFrame([position])
    scores = {
        k: float(probability(evaluate(model["tree"], frame), model["scale"])[0])
        for k, model in risks.items()
    }
    board = chess.Board(r["fen"])
    out = dict(
        fen=r["fen"],
        san=[board.san(board.parse_uci(u)) for u, _ in r["moves"]],
        history={key: r[key] for key in CONTEXT},
        moves=[dict(uci=u, evalCp=cp) for u, cp in r["moves"]],
        probabilities=q,
        risk=scores,
    )
    if edge:
        out["firstFeatures"] = x[0].tolist()
    else:
        before, after = r["target"]
        out.update(
            played=r["played"],
            mistake=value(before) - value(after) > 0.05,
            featureHash=hashlib.sha256(x.astype("<f4").tobytes()).hexdigest(),
        )
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["export", "sample"])
    args = parser.parse_args()
    lock = json.loads(Path("docs/v61-policy-results.json").read_text())["classical"]["lock"]
    verified(WEIGHTS, lock["policy"])
    policy = load_policy()
    sources = {k: verified(STUDY / f"risk-{k}.json", lock[k]) for k in RISKS}
    risks = {k: json.loads(v) for k, v in sources.items()}
    if args.stage == "export":
        packed = dict(
            prior=network(policy["prior"]),
            main=network(policy),
            counts=policy["counts"],
            priorColumns=BLIND_COLUMNS,
        )
        fixtures = [fixture(r, policy, risks, edge=True) for r in examples()]
        write(APP / "humanWeights.json", packed)
        for k, path in RISKS.items():
            (APP / path).write_bytes(sources[k])
        write(APP / "humanGoldens.json", fixtures)
        return

    report = json.loads((STUDY / "holdout.json").read_text())
    rows = [
        json.loads(line) for line in Path("data/v61/pairs/holdout.jsonl").read_text().splitlines()
    ]
    if report["lock"] != lock or len({r["site"] for r in rows}) != len(rows) or len(rows) != 640:
        raise ValueError("Expected the complete v6.1 November WASM holdout")
    OUT.mkdir(parents=True, exist_ok=True)
    write(
        OUT / "sample.json", [fixture(r, policy, {"classical": risks["classical"]}) for r in rows]
    )


if __name__ == "__main__":
    main()
