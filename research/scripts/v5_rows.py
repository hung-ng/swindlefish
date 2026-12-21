"""Construct training and comparison rows for the experimental curve."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import chess
import polars as pl
from build_history_rows import reference_logits
from sample_v5 import ROOT

from swindlefish.data.games import material_counts
from swindlefish.winprob.history import FEATURE_NAMES, eligible_plies, game_rows, sample_plies
from swindlefish.winprob.v5 import GEOMETRY, enrich, geometry


def tagged_training():
    """Rebuild the one-in-six validation sample used in the feature audit."""
    for path in sorted(Path("data/rows_v4").glob("*_p0375.parquet")):
        games = pl.read_parquet(
            Path("data/games_v4") / path.name, columns=["site", "moves"]
        ).gather_every(6)
        rows = pl.read_parquet(path).join(games.select("site"), on="site", how="semi")
        target = ROOT / ("features-p" + path.name)
        if not target.exists():
            out = []
            wanted = rows.group_by("site").agg(pl.col("ply_index").sort())
            for site, moves, plies in games.join(wanted, on="site").iter_rows():
                board = chess.Board()
                for i, uci in enumerate(moves[: plies[-1]], 1):
                    board.push_uci(uci)
                    if i in plies:
                        out.append((site, i, *geometry(board)))
            pl.DataFrame(out, schema=["site", "ply_index", *GEOMETRY], orient="row").write_parquet(
                target
            )
        geo = pl.read_parquet(target, columns=["site", "ply_index", *GEOMETRY])
        both = rows.join(geo, on=["site", "ply_index"], validate="1:1", maintain_order="left")
        if len(both) != len(rows):
            raise ValueError("incomplete geometry cache")
        yield enrich(both)


def flag_turn(g):
    # A disconnect or adjudication can credit the next player with a win.
    n = len(g["moves"])
    y = g["white_score"] if n % 2 == 0 else 1 - g["white_score"]
    return g["termination"] == "Time forfeit" and y <= 0.5


def clock_rows(g):
    n = len(g["moves"])
    t = [g["base_seconds"], *g["clock"]]
    level = (g["white_elo"] + g["black_elo"]) / 2
    for i in range(1, n + int(flag_turn(g))):
        yield (t[i - 1], t[i], g["base_seconds"], g["increment"], i, level, int(i == n))


def decision_rows(g, seed=0):
    plies = sample_plies(eligible_plies(g["eval_cp"], g["mate_in"]), site=g["site"], n=8, seed=seed)
    n = len(g["moves"])
    if flag_turn(g) and (g["eval_cp"][-1] is not None or g["mate_in"][-1] is not None):
        plies.append(n)
    if not plies:
        return []
    b = chess.Board()
    extra = []
    for i, uci in enumerate(g["moves"][: plies[-1]], 1):
        b.push_uci(uci)
        if i not in plies:
            continue
        if i == n:
            g = {
                **g,
                "material": g["material"] + material_counts(b),
                "legal_moves": [*g["legal_moves"], b.legal_moves.count()],
                "in_check": [*g["in_check"], b.is_check()],
            }
        extra.append(
            dict(zip(GEOMETRY, geometry(b), strict=True))
            | {
                "site": g["site"],
                "tagged": g.get("tagged", False),
                "flagged": i == n,
                "weight": 1.0 if i == n else max(1.0, (n - 1) / 8),
                "can_win": not b.has_insufficient_material(b.turn),
                "can_lose": not b.has_insufficient_material(not b.turn),
                "fen": b.fen(),
                "played": g["moves"][i] if i < n else "",
                "reply": g["moves"][i + 1] if i + 1 < n else "",
                "follow": g["moves"][i + 2] if i + 2 < n else "",
                "white_id": g.get("white_id", ""),
                "black_id": g.get("black_id", ""),
            }
        )
    features = game_rows(g, plies)
    return [row | {k: v[j] for k, v in features.items()} for j, row in enumerate(extra)]


def build(files, out, ratings=None, part=None):
    rows = []
    turns = []
    games = set()
    for path in sorted(files):
        for g in pl.read_parquet(path).iter_rows(named=True):
            if ratings is not None:
                data = ratings.get(g["site"], {})
                if data.get("half") != part or not data.get("white") or not data.get("black"):
                    continue
                g.update(white_elo=data["white"], black_elo=data["black"])
            if g["site"] in games:
                raise ValueError("duplicate game")
            games.add(g["site"])
            turns.extend(clock_rows(g))
            rows.extend(decision_rows(g))
    frame = pl.DataFrame(rows, infer_schema_length=None)
    v34, _ = reference_logits(frame, json.loads(Path("data/v34_report.json").read_text()))
    frame = enrich(
        frame.with_columns(
            pl.Series("v34_logit", v34), *[pl.col(k).cast(pl.Float32) for k in FEATURE_NAMES]
        )
    )
    frame.write_parquet(out)
    pl.DataFrame(
        turns,
        schema=["stm_clock", "opp_clock", "base_seconds", "increment", "ply", "level", "flagged"],
        orient="row",
        infer_schema_length=None,
    ).write_parquet(out.with_suffix(".turns.parquet"))
    print(out, len(games), len(rows), len(turns), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sets", nargs="+")
    p.add_argument("--source", default="d8-single-h2-n150")
    args = p.parse_args()
    ROOT.mkdir(parents=True, exist_ok=True)
    for name in args.sets:
        if name == "tagged":
            for i, frame in enumerate(tagged_training()):
                frame.write_parquet(ROOT / f"base-{i}.parquet")
        elif name in ("fit", "test"):
            build(
                Path("data/chesscom").glob("scored*/*.parquet"),
                ROOT / f"chess-{name}.parquet",
                json.loads(Path("data/chesscom/pregame.json").read_text()),
                name,
            )
        else:
            parts = list((ROOT / args.source).glob(name + "-*.parquet"))
            if len(parts) != 8:
                raise ValueError("Need eight complete shards")
            build(parts, ROOT / f"{args.source}-{name}.parquet")
