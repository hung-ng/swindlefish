"""Offline test of the two 23M temporal-chess-model checkpoints at step 1M."""

from __future__ import annotations

import argparse
import hashlib
import sys

import chess
import numpy as np
import polars as pl
from sample_v5 import ROOT
from scipy.special import softmax

SOURCE = "d8-single-h2-n150"
HASHES = {
    "blind": "109b2ca9598d48fede41c14132380d5c4f746db81dfd65ff0670c430bef3965b",
    "cond": "b310b898eab900b072817542cddd5c35c22d64a7d48830a45c2aa5f91f358dd3",
}


def inputs(row, g, encoding):
    i = row["ply_index"]
    board, hist, rep = encoding.build_history_from_position(chess.Board(), g["moves"][:i])
    assert board.fen() == row["fen"]
    t = [g["base_seconds"]] * 2 + g["clock"][:i]
    past = [max(0, t[j] - t[j + 2] + g["increment"]) for j in range(max(i - 8, 0), i)]
    ctx = encoding.ContextOptions(
        active_elo=row["stm_rating"],
        opponent_elo=row["opp_rating"],
        active_clock_s=row["stm_clock"],
        opponent_clock_s=row["opp_clock"],
        active_inc_s=g["increment"],
        opponent_inc_s=g["increment"],
        tc_base_s=g["base_seconds"],
        halfmove_clock=board.halfmove_clock,
    )
    return encoding.make_model_batch(
        board=board,
        board_history=hist,
        repetition_flags=rep,
        time_history_s=[0.0] * (8 - len(past)) + past,
        ctx=ctx,
    )


def main():
    import onnxruntime as rt

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", default=SOURCE)
    p.add_argument("--months", nargs="+", default=["2026-04", "2026-07", "2026-11"])
    p.add_argument("--stride", type=int, default=4)
    p.add_argument("--prefix", default="neural")
    a = p.parse_args()
    rt.disable_telemetry_events()
    directory = ROOT / "temporal-chess-model-main"
    encoder = directory / "inference/encoding.py"
    if (
        hashlib.sha256(encoder.read_bytes()).hexdigest()
        != "cbd1dc2a1d6e9404fe8ccf8a78e5b520f231d2e1fbcfce96ae8bdd8980666df2"
    ):
        raise ValueError("Check encoder version before running")
    sys.path.insert(0, str(directory))
    from inference import encoding

    opts = rt.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    sessions = {}
    for k, digest in HASHES.items():
        path = ROOT / (k + ".onnx")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(path)
        sessions[k] = rt.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
    for month in a.months:
        f = (
            pl.read_parquet(ROOT / f"{a.source}-{month}.parquet")
            .filter(~pl.col("flagged"))
            .gather_every(a.stride)
        )
        games = {
            g["site"]: g
            for g in pl.read_parquet(ROOT / a.source / f"{month}-*.parquet").iter_rows(named=True)
        }
        out = {k: [] for k in sessions}
        for chunk in f.iter_slices(24):
            batch = [
                inputs(row, games[row["site"]], encoding) for row in chunk.iter_rows(named=True)
            ]
            feed = {k: np.concatenate([b[k] for b in batch]) for k in batch[0]}
            for k, s in sessions.items():
                logits = s.run(["wdl_logits"], {t.name: feed[t.name] for t in s.get_inputs()})[0]
                out[k].extend(softmax(logits, axis=1) @ np.array([0, 0.5, 1]))
        f.with_columns([pl.Series(k, v) for k, v in out.items()]).write_parquet(
            ROOT / f"{a.prefix}-{month}.parquet"
        )
        print(month, len(f), flush=True)


if __name__ == "__main__":
    main()
