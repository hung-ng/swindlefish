"""Small neural forecasts with and without explicit piece placements."""

from pathlib import Path

import numpy as np
import polars as pl
from fit_v61 import BASE, OUT, played, sha
from next_score import MODEL, classical, game_weights, paired, save, separate
from sample_v6 import TRAIN, WINDOWS
from scipy import sparse
from scipy.special import expit
from sklearn.neural_network import MLPClassifier

from swindlefish.winprob.v6 import regularized
from swindlefish.winprob.v61 import bounded, logits

SEED = 7361
FEATURES = tuple(MODEL["score"]["features"])
LOG_SCALE = (
    "stm_clock",
    "opp_clock",
    "base_seconds",
    "increment",
    "stm_last_spent",
    "stm_recent_spent",
    "opp_last_spent",
    "opp_recent_spent",
    "stm_mean_spent",
    "mate_moves",
)
WORK = Path("data/next/neural")
EPOCHS = 9


def squares(fen):
    """Piece-square indices with Black's home rank reflected to rank one."""
    placement, side, *_ = fen.split()
    white = side == "w"
    at = 0
    for c in placement:
        if c.isdigit():
            at += int(c)
        elif c != "/":
            plane = "pnbrqk".index(c.lower()) + 6 * (c.isupper() != white)
            yield plane * 64 + (at ^ 56 if white else at)
            at += 1
    if at != 64 or side not in ("w", "b"):
        raise ValueError("Invalid FEN")


def placement(f):
    indices = []
    starts = [0]
    for fen in f["fen"]:
        indices.extend(squares(fen))
        starts.append(len(indices))
    return sparse.csr_matrix(
        (
            np.ones(len(indices), np.float32),
            np.array(indices, np.int32),
            np.array(starts, np.int32),
        ),
        shape=(len(f), 768),
    )


def context(f):
    x = f.select(FEATURES).to_numpy().astype(np.float32)
    for k in LOG_SCALE:
        j = FEATURES.index(k)
        x[:, j] = np.log1p(np.maximum(0, x[:, j]))
    ev = x[:, FEATURES.index("ev_cp")]
    return np.c_[
        np.nan_to_num(x),
        np.tanh(ev / 150),
        np.tanh(ev / 450),
        np.isnan(x[:, FEATURES.index("ev_lag1")]),
    ]


def draw_weights(y):
    if not np.isin(y, [0, 0.5, 1]).all():
        raise ValueError("Unexpected target")
    draws = np.flatnonzero(y == 0.5)
    rows = np.r_[np.arange(len(y)), draws]
    labels = np.r_[y == 1, np.ones(len(draws), dtype=bool)]
    return rows, labels, np.where(y[rows] == 0.5, 0.5, 1).astype(np.float32)


def sample():
    """Choose up to two played turns without replacement within every game."""
    rng = np.random.default_rng(SEED)
    blocks = []
    for month in TRAIN:
        for i in range(WINDOWS):
            path = BASE / f"{month}-{i}.parquet"
            f = played(pl.read_parquet(path))
            ids = pl.read_parquet(path.with_suffix(".games.parquet"), columns=["site"])
            if len(ids) != 4000 or set(f["site"]) != set(ids["site"]):
                raise ValueError(f"Wrong game roster in {path}")
            sample = f.with_columns(_rand=pl.Series(rng.random(len(f)))).filter(
                pl.col("_rand").rank("ordinal").over("site") <= 2
            )
            blocks.append(sample.select(*FEATURES, "site", "fen", "result"))
    f = pl.concat(blocks, how="vertical_relaxed")
    if f["site"].n_unique() != 256000:
        raise ValueError("Incomplete training set")
    return f


def scaled(f, center, scale):
    return np.clip((context(f) - center) / scale, -6, 6).astype(np.float32)


def train():
    WORK.mkdir(exist_ok=True, parents=True)
    f = sample()
    ctx = context(f)
    center = ctx.mean(axis=0, dtype=np.float64)
    scale = np.maximum(ctx.std(axis=0, dtype=np.float64), 0.01)
    x = scaled(f, center, scale)
    rows, y, w = draw_weights(f["result"].to_numpy())
    print("train", len(f), flush=True)
    for variant in ("context", "board"):
        model = MLPClassifier(
            hidden_layer_sizes=(48, 24),
            activation="relu",
            learning_rate_init=0.002,
            batch_size=1024,
            random_state=SEED,
            alpha=0.4,
            shuffle=True,
        )
        matrix = x if variant == "context" else sparse.hstack([x, placement(f)], format="csr")
        inputs = matrix[rows]
        for i in range(EPOCHS):
            model.partial_fit(inputs, y, classes=[False, True], sample_weight=w)
            print(variant, i + 1, round(model.loss_, 6), flush=True)
        path = WORK / f"{variant}.npz"
        np.savez_compressed(
            path,
            center=center,
            scale=scale,
            features=FEATURES,
            rows=len(f),
            epochs=EPOCHS,
            **{f"w{i}": a for i, a in enumerate(model.coefs_)},
            **{f"b{i}": a for i, a in enumerate(model.intercepts_)},
        )
        predict = network(f.head(128), variant)
        np.testing.assert_allclose(
            expit(predict), model.predict_proba(matrix[:128])[:, 1], atol=2e-6
        )


def network(f, variant):
    with np.load(WORK / f"{variant}.npz", allow_pickle=False) as model:
        if tuple(model["features"]) != FEATURES or model["epochs"] != EPOCHS:
            raise ValueError("Mismatched neural weights")
        x = scaled(f, model["center"], model["scale"])
        if variant == "board":
            x = sparse.hstack([x, placement(f)], format="csr")
        for i in range(3):
            x = x @ model[f"w{i}"] + model[f"b{i}"]
            if i != 2:
                x = np.maximum(0, x)
        return x[:, 0].astype(float)


def inputs(f):
    z = logits(MODEL, f)
    cols = {"v61_scale": np.c_[z, np.ones(len(f))]}
    for variant in ("context", "board"):
        s = network(f, variant)
        cols[variant] = np.c_[s, np.ones(len(f))]
        cols[variant + "_blend"] = np.c_[z, np.ones(len(f)), s - z]
    return cols


def fit(f):
    weights = game_weights(f)
    out = {}
    for k, x in inputs(f).items():
        blend = x.shape[1] == 3
        out[k] = regularized(
            x,
            f["result"].to_numpy(),
            [1.0, 0.0] + ([0.0] if blend else []),
            [(0.5, 2), (-1, 1)] + ([(0, 0.5)] if blend else []),
            penalty=35,
            weights=weights / weights.mean(),
        )
    return out


def audit(f, variant):
    """Count local violations when only one model input changes."""
    base = network(f, variant)
    out = {}
    for k, step in (("ev_cp", 50), ("stm_clock", 5), ("gap", 100)):
        mask = (f["mate_sign"] == 0).to_numpy() & (f["ev_cp"] < 950).to_numpy()
        raised = network(f.with_columns((pl.col(k) + step).alias(k)), variant)
        out[k] = dict(
            eligible=int(mask.sum()), decreased=int(((raised < base - 1e-6) & mask).sum())
        )
    return out


def score():
    panels = classical()
    train_ids = pl.concat(
        [
            pl.read_parquet(BASE / f"{m}-{i}.games.parquet", columns=["site"])
            for m in TRAIN
            for i in range(WINDOWS)
        ]
    )
    separate(train_ids, *panels.values())
    weights = fit(panels["september"])
    with np.load(WORK / "board.npz") as saved:
        out = dict(
            train_games=len(train_ids),
            train_rows=int(saved["rows"]),
            epochs=EPOCHS,
            reference=sha(OUT),
            calibration_games=32000,
            weights=weights,
        )
    for name in ("october", "november"):
        f = panels[name]
        pred = {k: bounded(f, x @ weights[k]) for k, x in inputs(f).items()}
        ref = bounded(f, logits(MODEL, f))
        out[name] = {k: paired(f, ref, p) for k, p in pred.items()}
        out[name]["board_vs_context"] = paired(f, pred["context"], pred["board"])
        out[name]["blend_vs_scale"] = paired(f, pred["v61_scale"], pred["board_blend"])
        out[name]["sensitivity"] = {k: audit(f, k) for k in ("context", "board")}
    save("neural", out)


if __name__ == "__main__":
    train()
    score()
