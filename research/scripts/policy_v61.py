"""Fit a small conditional model of human moves, then measure error risk separately."""

from __future__ import annotations

import json
import math
import random
from pathlib import Path

import chess
import numpy as np
import polars as pl
from classical_v6 import FOLDER, files
from fit_mistake import records
from sample_v6 import ROOT, TRAIN, WINDOWS

from swindlefish.winprob.mistake import CHOICE
from swindlefish.winprob.policy_v61 import (
    BLIND_COLUMNS,
    WORTH,
    inputs,
    load_policy,
    move_weights,
    normalize,
    predict,
    prior_key,
    standardize,
    tactics,
    with_prior,
)

__all__ = ["load_policy", "move_weights"]

OUT = Path("data/v61/policy")
MAX = 20


def raw_records(split, mode="classical"):
    if mode == "nnue":
        yield from records(split)
    elif split == "test12":
        # Join actual WASM searches with a fresh Maia call on each FEN.
        for row in (OUT / "wasm.jsonl").read_text().splitlines():
            yield json.loads(row)
    else:
        for name in files(split):
            with (FOLDER / name).open() as f:
                for row in f:
                    yield json.loads(row)


def fit_prior():
    # Exclude all examples used to learn the policy or downstream risk.
    exclude = {r["site"] for r in raw_records("train")}
    counts = [0] * 4096
    n = 0
    ids = set()
    for month in TRAIN:
        for i in range(WINDOWS):
            df = pl.read_parquet(
                ROOT / "d6-k2-n4000" / f"{month}-{i}.parquet",
                columns=["site", "played", "ply", "flagged"],
            )
            for site, uci, ply, flagged in df.iter_rows():
                if flagged or site in exclude:
                    continue
                ids.add(site)
                counts[prior_key(uci, ply % 2 == 0)] += 1
                n += 1
    if not ids or ids & exclude:
        raise ValueError("Expected disjoint games")
    data = dict(games=len(ids), positions=n, excluded=len(exclude), counts=counts)
    (OUT / "prior.json").write_text(json.dumps(data, separators=(",", ":")))
    (OUT / "seen.txt").write_text("".join(s + "\n" for s in sorted(ids | exclude)))
    print({k: v for k, v in data.items() if k != "counts"}, flush=True)


def prepare_rows(rows, counts):
    xs = []
    targets = []
    for i, row in enumerate(rows):
        v = inputs(row, counts)
        n = len(v)
        padded = np.zeros((MAX, v.shape[1]), dtype=np.float32)
        padded[:n] = v
        xs.append(padded)
        y = np.zeros((MAX, 3), dtype=np.float32)
        y[:n, 0] = 1
        y[:n, 1] = row["maia"]
        y[:n, 2] = [u == row["played"] for u, _ in row["moves"]]
        targets.append(y)
        if i % 2000 == 1999:
            print("Prepared", i + 1, flush=True)
    return np.stack(xs), np.stack(targets)


def prepare_cache(split, mode):
    data = json.loads((OUT / "prior.json").read_text())
    x, y = prepare_rows(raw_records(split, mode), data["counts"])
    path = OUT / f"{mode}-{split}.npz"
    np.savez(path, x=x, y=y)
    print(path, x.shape, flush=True)


def packed(split, mode):
    data = np.load(OUT / f"{mode}-{split}.npz")
    return data["x"], data["y"]


def save_policy(path, model):
    out = {k: v.tolist() for k, v in model.items() if k != "prior"}
    if "prior" in model:
        out["prior"] = {k: v.tolist() for k, v in model["prior"].items()}
    out["counts"] = json.loads((OUT / "prior.json").read_text())["counts"]
    path.write_text(json.dumps(out, allow_nan=False, separators=(",", ":")))


def target(y, teacher):
    """Normalize Maia over candidates. A missing human move contributes no one-hot mass."""
    p = y[:, :, 1]
    p = p / np.maximum(p.sum(axis=1, keepdims=True), 1e-8)
    return teacher * p + (1 - teacher) * y[:, :, 2]


def gradients(a, y, valid, w, b, v):
    h = np.tanh(a @ w + b)
    p = normalize(h @ v, valid)
    dz = (p * y.sum(axis=1, keepdims=True) - y) / len(p)
    dv = h.reshape(-1, len(v)).T @ dz.ravel()
    dh = dz.reshape(-1, 1) * v * (1 - np.square(h.reshape(-1, len(v))))
    return (a.reshape(-1, w.shape[0]).T @ dh, dh.sum(axis=0), dv)


def train_policy(x, y, teacher=0.75, base=False, epochs=15, seed=613):
    """Minimize per-position cross entropy with a small shared network and Adam."""
    rng = np.random.default_rng(seed)
    if base:
        x = x[:, :, : len(CHOICE)]
    valid = y[:, :, 0] > 0
    a = x[valid]
    model = dict(
        mean=a.mean(axis=0, dtype=np.float64).astype(np.float32),
        std=np.maximum(0.06, a.std(axis=0, dtype=np.float64)).astype(np.float32),
    )
    del a
    t = target(y, teacher)
    width = 48
    w = rng.normal(scale=x.shape[2] ** -0.5, size=(x.shape[2], width)).astype(np.float32)
    b = np.zeros(width, np.float32)
    v = rng.normal(scale=0.08, size=width).astype(np.float32)
    params = (w, b, v)
    mean = [np.zeros_like(z) for z in params]
    sq = [np.zeros_like(z) for z in params]
    batch = 128
    step = 0
    for epoch in range(epochs):
        rate = 0.004 * (0.2 + 0.8 * math.cos(math.pi * epoch / (2 * epochs)) ** 2)
        order = rng.permutation(len(y))
        for i in range(0, len(y), batch):
            rows = order[i : i + batch]
            a = standardize(x[rows], model)
            step += 1
            grads = gradients(a, t[rows], valid[rows], w, b, v)
            for j, (param, g) in enumerate(zip(params, grads, strict=True)):
                g += 0.00015 * param
                mean[j] = 0.9 * mean[j] + 0.1 * g
                sq[j] = 0.999 * sq[j] + 0.001 * g * g
                param -= (
                    rate / (1 - 0.9**step) * mean[j] / (np.sqrt(sq[j] / (1 - 0.999**step)) + 1e-7)
                )
    model.update(w=w, b=b, v=v)
    return model


def move_arrays(q, y):
    played = y[:, :, 2]
    ranked = np.argsort(-q, axis=1, kind="stable")
    hits = np.take_along_axis(played, ranked, axis=1)
    covered = played.sum(axis=1) > 0
    p = (q * played).sum(axis=1)
    return dict(
        top1=hits[:, 0],
        top3=hits[:, :3].sum(axis=1),
        reciprocal_rank=(hits / np.arange(1, MAX + 1)).sum(axis=1),
        covered_nll=-np.log(np.maximum(p[covered], 1e-8)),
    )


def summarize(q, y):
    return {k: float(v.mean(dtype=float)) if len(v) else None for k, v in move_arrays(q, y).items()}


SETTINGS = {
    "base_grouped": dict(base=True),
    "human_grouped": dict(teacher=0.0),
    "maia_grouped": dict(teacher=1.0),
    "compact_grouped": dict(teacher=0.75),
    "augmented_human": dict(teacher=0.0),
    "augmented_teacher": dict(teacher=1.0),
    "augmented_compact": dict(teacher=0.75),
}


def train_prior():
    cache = np.load(OUT / "aux.npz")
    model = train_policy(cache["x"], cache["y"], teacher=0.0, epochs=9)
    save_policy(OUT / "prior_model.json", model)
    return model


def trial():
    prior = train_prior()
    x, y = packed("train", "classical")
    valid = [packed("cal12", mode) for mode in ("classical", "nnue")]
    results = {}
    for k, args in SETTINGS.items():
        model = train_policy(with_prior(x, prior) if k.startswith("augmented_") else x, y, **args)
        if k.startswith("augmented_"):
            model["prior"] = prior
        save_policy(OUT / f"{k}.json", model)
        results[k] = [summarize(predict(model, v, z[:, :, 0] > 0), z) for v, z in valid]
        print(k, results[k], flush=True)
    (OUT / "trials.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")


def blind_inputs(b, m, context):
    fr, to = m.from_square, m.to_square
    piece = b.piece_type_at(fr)
    capture = WORTH[b.piece_type_at(to) or int(b.is_en_passant(m))]
    check = int(b.gives_check(m))
    threat = b.is_attacked_by(not b.turn, fr)
    danger = b.is_attacked_by(not b.turn, to)
    descriptor = dict(capture=capture, check=check, piece=piece)
    return [
        piece,
        capture,
        b.is_castling(m),
        check,
        bool(m.promotion),
        threat,
        bool(b.attackers_mask(b.turn, to) & ~chess.BB_SQUARES[fr]),
        danger,
        threat and not danger,
        chess.square_distance(fr, to),
        chess.square_distance(to, b.king(not b.turn)),
        (to // 8 - fr // 8) * (1 if b.turn else -1),
        abs(2 * (to % 8) - 7) + abs(2 * (to // 8) - 7),
        *context[:4],
        *[piece == j for j in range(1, 7)],
        capture > 0,
        *tactics(b, m.uci(), descriptor),
        *context[4:],
    ]


def blind_context(b, row, legal):
    return [
        row["ply"],
        legal,
        row["stm_rating"],
        b.is_check(),
        math.log1p(row["stm_clock"]),
        math.log1p(row["base_seconds"] + 40 * row["increment"]),
        row["stm_rating"] - row["opp_rating"],
        row["increment"],
        row["stm_clock"] <= 10,
        bool(b.queens),
    ]


def auxiliary():
    """Learn from one played move and up to five uniform alternatives per extra game."""
    rng = random.Random(618)
    exclude = {r["site"] for r in raw_records("train")}
    columns = [
        "site",
        "ply",
        "fen",
        "played",
        "flagged",
        "stm_rating",
        "opp_rating",
        "stm_clock",
        "base_seconds",
        "increment",
    ]
    games = 2000 * len(TRAIN) * WINDOWS
    x = np.zeros((games, 6, len(BLIND_COLUMNS)), dtype=np.float32)
    y = np.zeros((games, 6, 3), dtype=np.float32)
    i = 0
    for month in TRAIN:
        for j in range(WINDOWS):
            df = pl.read_parquet(ROOT / "d6-k2-n4000" / f"{month}-{j}.parquet", columns=columns)
            idx = 0
            for row in (
                df.filter(~pl.col("flagged"))
                .sample(fraction=1.0, shuffle=True, seed=611)
                .iter_rows(named=True)
            ):
                if row["site"] in exclude:
                    continue
                exclude.add(row["site"])
                b = chess.Board(row["fen"])
                played = b.parse_uci(row["played"])
                moves = [m for m in b.legal_moves if m != played]
                if not moves:
                    continue
                context = blind_context(b, row, len(moves) + 1)
                choices = [played, *rng.sample(moves, min(5, len(moves)))]
                x[i, : len(choices)] = [blind_inputs(b, m, context) for m in choices]
                y[i, : len(choices), 0] = 1
                y[i, 0, 2] = 1
                i += 1
                idx += 1
                if idx == 2000:
                    break
        print(month, i, flush=True)
    if i != games:
        raise ValueError("Not enough games")
    np.savez(OUT / "aux.npz", x=x, y=y)
