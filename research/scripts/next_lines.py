"""Expand likely moves and their legal replies before reading the result."""

import argparse
import json
import shutil
from functools import cache
from pathlib import Path

import chess
import numpy as np
import polars as pl
from combine_v61 import aligned
from fit_v61 import OUT, sha
from pairs_v61 import FOLDER
from rows_v6 import ENGINE, Search
from search_depth11 import convert, search
from validate_v5 import compare

from swindlefish.engines.maia import MAIA_RATINGS, MaiaPool, nearest_maia_rating
from swindlefish.winprob.mistake import value
from swindlefish.winprob.v6 import regularized
from swindlefish.winprob.v61 import bounded, logits

WORK = Path("data/next/trees")
SPLITS = {"train": 2400, "check": 800, "test": 1200}
REPORT = Path("docs/next-lines.json")


def expand(row, sf, maia):
    """Use a common set of branches including the engine's first move."""
    moves, p = row["moves"], np.asarray(row["maia"])
    board = chess.Board(row["fen"])
    if (
        len(moves) != len(p)
        or len({u for u, _ in moves}) != min(20, board.legal_moves.count())
        or any(chess.Move.from_uci(u) not in board.legal_moves for u, _ in moves)
        or not 0 < p.sum() <= 1 + 1e-8
        or (p < 0).any()
        or moves[0][1] != max(s for _, s in moves)
    ):
        raise ValueError("Incomplete first search")
    indices = sorted({0, *np.argsort(-p, kind="stable")[:3]})
    replies = []
    for i in indices:
        b = board.copy(stack=False)
        b.push_uci(moves[i][0])
        reply_moves = []
        if b.is_game_over():
            # Record values from the original mover's perspective.
            scores = [1.0 if b.is_checkmate() else 0.5]
            weights = [1.0]
        else:
            legal = {m.uci() for m in b.legal_moves}
            lines = convert(search(sf, b.fen(), len(legal), "classical", legal, depth=7)[0])
            policy = (
                maia.policy(b, nearest_maia_rating(row["opp_rating"]))
                if len(legal) > 1
                else {b.parse_uci(lines[0][0]): 1.0}
            )
            if set(policy) != set(b.legal_moves):
                raise ValueError("Incomplete reply distribution")
            scores = [1 - value(cp) for _, cp, _ in lines]
            reply_moves = [u for u, _, _ in lines]
            weights = [policy[b.parse_uci(u)] for u in reply_moves]
        replies.append(
            dict(
                move=moves[i][0],
                replies=reply_moves,
                scores=scores,
                prob=p[i],
                once=value(moves[i][1]),
                best=min(scores),
                uniform=float(np.mean(scores)),
                maia=float(np.average(scores, weights=weights)),
            )
        )
    return dict(site=row["site"], fen=row["fen"], ply=row["ply"], branches=replies)


def calculate(branches):
    p = np.array([b["prob"] for b in branches])
    base = branches[0]["once"]
    mass = p.sum()
    if not 0 < mass <= 1 + 1e-8:
        raise ValueError("Invalid branch mass")

    def backed_up(key, uniform=False):
        v = np.array([b[key] for b in branches])
        return base + float((mass * v.mean() if uniform else p @ v) - mass * base)

    return dict(
        root=base,
        one=backed_up("once"),
        engine=branches[0]["best"],
        uniform=backed_up("uniform", True),
        two=backed_up("maia"),
        best_reply=backed_up("best"),
        mass=float(mass),
        expanded=len(p),
    )


def source(split, index):
    return FOLDER / f"{split}-{index}.jsonl"


@cache
def lc0_build():
    binary = shutil.which("lc0")
    if not binary:
        raise ValueError("Install Lc0 to verify the reply policy")
    with MaiaPool() as pool:
        pool.engine(1500)
        return dict(binary=sha(Path(binary)), identity=pool.identity)


def validate_cache(saved, meta):
    if saved["inputs"] != meta or saved["lc0"] != meta["lc0"]["identity"]:
        raise ValueError("Stale tree cache or changed Lc0 build")


def metadata(path):
    return dict(
        lc0=lc0_build(),
        engine=sha(ENGINE),
        source=sha(path),
        depth=7,
        nnue=False,
        maia=[sha(Path(f"engines/weights/maia-{band}.pb.gz")) for band in MAIA_RATINGS],
        implementation=sha(Path(__file__)),
    )


def collect():
    WORK.mkdir(parents=True, exist_ok=True)
    with Search(16) as sf, MaiaPool() as pool:
        sf.send("setoption name Use NNUE value false")
        for split in SPLITS:
            for i in range(8):
                path = source(split, i)
                out = WORK / path.with_suffix(".json").name
                meta = metadata(path)
                if out.exists():
                    validate_cache(json.loads(out.read_text()), meta)
                    continue
                trees = []
                for line in path.read_text().splitlines():
                    row = json.loads(line)
                    trees.append(
                        expand(
                            {
                                k: row[k]
                                for k in ("site", "fen", "ply", "opp_rating", "moves", "maia")
                            },
                            sf,
                            pool,
                        )
                    )
                if pool.identity != meta["lc0"]["identity"]:
                    raise ValueError("Different Lc0 process identity")
                tmp = out.with_suffix(".partial")
                tmp.write_text(
                    json.dumps(dict(inputs=meta, lc0=pool.identity, trees=trees), allow_nan=False)
                )
                tmp.replace(out)
                print(path.name, len(trees), flush=True)


def panel(split):
    data = []
    for i in range(8):
        path = source(split, i)
        saved = json.loads((WORK / path.with_suffix(".json").name).read_text())
        validate_cache(saved, metadata(path))
        for line, t in zip(path.read_text().splitlines(), saved["trees"], strict=True):
            row = json.loads(line)
            branches = t.pop("branches")
            if t != {k: row[k] for k in ("site", "fen", "ply")}:
                raise ValueError("Mismatched position")
            data.append(t | calculate(branches))
    if len(data) != SPLITS[split] or len({r["site"] for r in data}) != len(data):
        raise ValueError("Missing or repeated decision")
    return aligned(split, pl.DataFrame(data))


def design(f, model):
    z = logits(model, f)
    root = f["root"].to_numpy()
    basic = np.c_[z, np.ones(len(z))]
    control = np.c_[basic, root - 0.5]
    return {
        "scale": basic,
        "root": control,
        **{
            name: np.c_[control, f[name].to_numpy() - root]
            for name in ("engine", "one", "uniform", "best_reply", "two")
        },
    }


def score():
    bundle = json.loads(OUT.read_text())
    train = panel("train")
    seen = set(train["site"])
    fits = {}
    for name, x in design(train, bundle).items():
        fits[name] = regularized(
            x,
            train["result"].to_numpy(),
            [1] + [0] * (x.shape[1] - 1),
            [(0.5, 2)] + [(-4, 4)] * (x.shape[1] - 1),
            penalty=2,
        )
    report = {"train_games": len(train), "weights": fits}
    for part in ("check", "test"):
        f = panel(part)
        if not seen.isdisjoint(f["site"]):
            raise ValueError("Game reused across splits")
        seen.update(f["site"])
        y = f["result"].to_numpy()
        pred = {k: bounded(f, x @ fits[k]) for k, x in design(f, bundle).items()}
        pred["original"] = bounded(f, logits(bundle, f))
        report[part] = dict(
            mass=f["mass"].mean(),
            branches=f["expanded"].sum(),
            versus_original={
                k: compare(f, y, pred["original"], q) for k, q in pred.items() if k != "original"
            },
            two_vs={k: compare(f, y, q, pred["two"]) for k, q in pred.items() if k != "two"},
        )
    REPORT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["collect", "score"])
    args = parser.parse_args()
    collect() if args.mode == "collect" else score()
