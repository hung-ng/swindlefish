"""Reweight the same first branches and replies with Maia-3 history."""

import argparse
import json
from collections import deque
from pathlib import Path

import chess
import numpy as np
import polars as pl
from fit_v61 import sha
from next_lines import SPLITS, WORK, calculate, design, metadata, panel, source, validate_cache
from next_policy_models import CHECKSUM, neural
from next_score import MODEL, save
from pairs_v61 import ROOT, SETS, V6
from rows_v6 import parse
from sample_v6 import WINDOWS, read
from validate_v5 import compare

from swindlefish.winprob.v6 import regularized
from swindlefish.winprob.v61 import bounded, logits

CACHE = Path("data/next/trees3")


def history(g, ply):
    b = chess.Board()
    prior = deque([b.fen()], maxlen=8)
    for san in g["moves"][:ply]:
        b.push_san(san)
        prior.append(b.fen())
    return list(prior)


def tree(row, past, record):
    if past[-1] != row["fen"] or any(record[k] != row[k] for k in ("site", "ply", "fen")):
        raise ValueError("Wrong board history")
    b = chess.Board(past[-1])
    own, other = row["stm_rating"], row["opp_rating"]
    root = dict(history=past, moves=sorted(m.uci() for m in b.legal_moves), stm=own, opp=other)
    replies = []
    for branch in record["branches"]:
        child = b.copy(stack=False)
        child.push_uci(branch["move"])
        moves, scores = branch["replies"], branch["scores"]
        x = None
        if child.is_game_over():
            if moves or scores != [1.0 if child.is_checkmate() else 0.5]:
                raise ValueError("Invalid terminal branch")
        else:
            legal = {m.uci() for m in child.legal_moves}
            if set(moves) != legal or len(moves) != len(legal) or len(scores) != len(moves):
                raise ValueError("Missing or repeated reply")
            x = dict(history=past[-7:] + [child.fen()], moves=moves, stm=other, opp=own)
        replies.append((branch["move"], branch["once"], scores, x))
    return root, replies


def policies(trees):
    inputs = []
    for root, replies in trees:
        inputs.append(root)
        inputs.extend(x for _, _, _, x in replies if x is not None)
    iterator = iter(neural(inputs, "maia3"))

    def prob():
        p = next(iterator).astype(float)
        if not np.isclose(p.sum(), 1.0, atol=1e-6) or np.any(p < 0):
            raise ValueError("Invalid probability")
        return p / p.sum()

    for root, replies in trees:
        first = dict(zip(root["moves"], prob(), strict=True))
        branches = []
        for u, once, scores, x in replies:
            weights = prob() if x is not None else [1.0]
            branches.append(
                dict(
                    prob=first[u],
                    once=once,
                    best=min(scores),
                    uniform=float(np.mean(scores)),
                    maia=float(np.average(scores, weights=weights)),
                )
            )
        yield branches
    if next(iterator, None) is not None:
        raise ValueError("Unexpected output")


def archive(split, i):
    month = SETS[split][0]
    base = ROOT if split == "test" else V6
    return base / "windows" / f"{month}-{i}.zst"


def inputs(split, i):
    return dict(
        **metadata(source(split, i)),
        module=sha(Path(__file__)),
        tree=sha(WORK / f"{split}-{i}.json"),
        archive=sha(archive(split, i)),
        policy=CHECKSUM["maia3-5m.pt"],
        loader=sha(Path(__file__).with_name("next_policy_models.py")),
    )


def collect():
    import torch

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    CACHE.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        for i in range(WINDOWS):
            out = CACHE / f"{split}-{i}.json"
            meta = inputs(split, i)
            if out.exists() and json.loads(out.read_text())["inputs"] == meta:
                continue
            rows = list(map(json.loads, source(split, i).read_text().splitlines()))
            wanted = {r["site"]: r["ply"] for r in rows}
            histories = {}
            for text in read(archive(split, i)):
                g = parse(text)
                if g and g["site"] in wanted:
                    histories[g["site"]] = history(g, wanted[g["site"]])
                    if len(histories) == len(wanted):
                        break
            saved = json.loads((WORK / f"{split}-{i}.json").read_text())
            validate_cache(saved, metadata(source(split, i)))
            trees = [
                tree(r, histories[r["site"]], record)
                for r, record in zip(rows, saved["trees"], strict=True)
            ]
            branches = list(policies(trees))
            tmp = out.with_suffix(".partial")
            tmp.write_text(json.dumps(dict(inputs=meta, branches=branches), allow_nan=False))
            tmp.replace(out)
            print(out.name, len(trees), flush=True)


def frame(split):
    summaries = []
    for i in range(WINDOWS):
        name = f"{split}-{i}.json"
        new = json.loads((CACHE / name).read_text())
        if new["inputs"] != inputs(split, i):
            raise ValueError("Changed model or positions")
        old = json.loads((WORK / name).read_text())
        for before, after in zip(old["trees"], new["branches"], strict=True):
            for a, b in zip(before["branches"], after, strict=True):
                if any(a[k] != b[k] for k in ("once", "best", "uniform")):
                    raise ValueError("Different reply search")
            summaries.append(calculate(after))
    f = panel(split)
    return f.with_columns(
        *[pl.Series("new_" + k, [r[k] for r in summaries]) for k in ("one", "two", "mass")]
    )


def matrices(f):
    d = design(f, MODEL)
    for k in ("new_one", "new_two"):
        d[k] = np.c_[d["root"], (f[k] - f["root"]).to_numpy()]
    return d


def score():
    train = frame("train")
    seen = set(train["site"])
    fits = {}
    for k, x in matrices(train).items():
        n = x.shape[1] - 1
        fits[k] = regularized(
            x, train["result"].to_numpy(), [1] + [0] * n, [(0.5, 2)] + [(-4, 4)] * n, penalty=2
        )
    out = dict(fit=len(train), weights=fits)
    for part in ("check", "test"):
        f = frame(part)
        if not seen.isdisjoint(f["site"]):
            raise ValueError("Repeated game")
        seen.update(f["site"])
        p = {k: bounded(f, x @ fits[k]) for k, x in matrices(f).items()}
        p["original"] = bounded(f, logits(MODEL, f))
        out[part] = dict(
            games=len(f),
            old_mass=f["mass"].mean(),
            new_mass=f["new_mass"].mean(),
            new_two_vs={
                k: compare(f, f["result"].to_numpy(), v, p["new_two"])
                for k, v in p.items()
                if k != "new_two"
            },
        )
    save("lines3", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["collect", "score"])
    collect() if parser.parse_args().mode == "collect" else score()
