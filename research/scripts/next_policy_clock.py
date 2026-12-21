"""Fit additive corrections to Maia-3 on September alone."""

import math
from pathlib import Path

import chess
import numpy as np
from next_policy_data import OUT, digest
from next_policy_models import read_rows

SEEDS = (122, 765, 3019)
# Keep the architecture and initial parameters identical. Hide successive groups of inputs.
CONTEXT = {"blind": 7, "control": 9, "own": 12, "both": 15}


def features(x, p):
    b = chess.Board(x["history"][-1])
    base = x["base"]
    own, other = x["clock"], x["other"]
    context = [
        (x["stm"] - 1500) / 400,
        (x["opp"] - x["stm"]) / 400,
        min(x["ply"] / 60, 2),
        b.is_check(),
        b.occupied.bit_count() / 32,
        len(x["moves"]) / 40,
        max(p),
        (math.log1p(base) - 5) / 2,
        math.log1p(x["inc"]),
        (math.log1p(own) - 4) / 2,
        own < 10,
        own < 3,
        (math.log1p(other) - 4) / 2,
        other < 10,
        other < 3,
    ]
    moves = []
    for u, q in zip(x["moves"], p, strict=True):
        m = chess.Move.from_uci(u)
        piece = b.piece_type_at(m.from_square)
        moves.append(
            [
                max(math.log(max(q, 1e-12)), -10) / 3,
                q,
                b.is_capture(m),
                b.gives_check(m),
                chess.square_distance(m.from_square, m.to_square) / 7,
                piece == chess.PAWN,
                piece == chess.KING,
                b.is_castling(m),
            ]
        )
    return context, moves


def tensors(rows, p):
    import torch

    n, width = p.shape
    c = np.empty((n, CONTEXT["both"]), dtype="f")
    a = np.zeros((n, width, 8), dtype="f")
    valid = np.arange(width) < np.array([len(r["x"]["moves"]) for r in rows])[:, None]
    for i, row in enumerate(rows):
        ctx, moves = features(row["x"], p[i, valid[i]])
        c[i] = ctx
        a[i, : len(moves)] = moves
    prior = np.where(valid, np.log(np.maximum(p, 1e-12)), -np.inf).astype("f")
    return torch.from_numpy(c), torch.from_numpy(a), torch.from_numpy(prior)


def adjusted(model, batch):
    context, moves, prior = batch
    # A small net chooses one set of move-feature weights per position.
    return prior + (moves @ model(context).unsqueeze(-1)).squeeze(-1)


def fit(rows, p):
    import torch
    from torch import nn

    data = tensors(rows, p)
    y = torch.tensor([row["x"]["moves"].index(row["played"]) for row in rows])
    fitted = {}
    for name, size in CONTEXT.items():
        for seed in SEEDS:
            torch.manual_seed(seed)
            model = nn.Sequential(nn.Linear(CONTEXT["both"], 16), nn.Tanh(), nn.Linear(16, 8))
            nn.init.zeros_(model[-1].weight)
            nn.init.zeros_(model[-1].bias)
            optimizer = torch.optim.AdamW(model.parameters(), lr=0.003)
            for _ in range(5):
                for ids in torch.randperm(len(y)).split(256):
                    batch = [a[ids] for a in data]
                    batch[0][:, size:] = 0
                    loss = nn.functional.cross_entropy(adjusted(model, batch), y[ids])
                    optimizer.zero_grad()
                    loss.backward()
                    optimizer.step()
            fitted[name, seed] = model.eval()
    return fitted


def predict(fitted, rows, p):
    import torch

    c, moves, prior = tensors(rows, p)
    with torch.inference_mode():
        for name, size in CONTEXT.items():
            masked = c.clone()
            masked[:, size:] = 0
            batch = masked, moves, prior
            logits = [adjusted(fitted[name, seed], batch) for seed in SEEDS]
            yield name, torch.stack(logits).mean(dim=0).softmax(dim=1).numpy()


def clock_inputs(split):
    return [
        digest(Path(__file__)),
        digest(OUT / "september.jsonl"),
        digest(OUT / "september-maia3.npz"),
        digest(OUT / f"{split}-maia3.npz"),
    ]


def matrix(name, rows, split, source):
    lengths = np.asarray([len(row["x"]["moves"]) for row in rows])
    with np.load(OUT / f"{split}-{name}.npz", allow_pickle=False) as saved:
        if saved["source"] != source or saved["name"] != name:
            raise ValueError("Wrong sample or policy")
        if name in CONTEXT and saved["inputs"].tolist() != clock_inputs(split):
            raise ValueError("Clock fit inputs changed")
        p = saved["p"]
    if p.shape != (lengths.sum(),):
        raise ValueError("Wrong legal move count")
    result = np.zeros((len(rows), lengths.max()))
    result[np.arange(lengths.max()) < lengths[:, None]] = p
    if not np.isfinite(p).all() or min(p) < 0 or not np.allclose(result.sum(1), 1, rtol=1e-6):
        raise ValueError("Invalid probability distribution")
    return result


def main():
    import torch

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    rows, source = read_rows("september")
    fitted = fit(rows, matrix("maia3", rows, "september", source))
    print("Fitted on September", len(rows), flush=True)
    for split in ("october", "november"):
        rows, source = read_rows(split)
        p = matrix("maia3", rows, split, source)
        widths = np.asarray([len(row["x"]["moves"]) for row in rows])
        legal = np.arange(p.shape[1]) < widths[:, None]
        inputs = clock_inputs(split)
        for name, result in predict(fitted, rows, p):
            np.savez(
                OUT / f"{split}-{name}.npz",
                p=result[legal],
                source=source,
                name=name,
                inputs=inputs,
            )
        print("Predicted", split, len(rows), flush=True)


if __name__ == "__main__":
    main()
