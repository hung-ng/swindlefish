"""Secondary checks on the two sources of evaluations in a review."""

from __future__ import annotations

from dataclasses import asdict

import numpy as np
import polars as pl
from failure_v61 import diagnose
from mistake_rows import LINE, scalar
from pairs_v61 import records
from rows_v6 import Search, parse, plies
from sample_v6 import WINDOWS, read
from sample_v61 import MONTH, ROOT
from validate_v5 import compare, tree4
from validate_v6 import align

from swindlefish.data.games import extract_game
from swindlefish.winprob.history import EVAL_CLAMP_CP, game_rows
from swindlefish.winprob.v6 import forecasts as v6
from swindlefish.winprob.v61 import forecasts


def annotations(sites):
    rows = []
    found = set()
    for i in range(WINDOWS):
        for text in read(ROOT / "windows" / f"{MONTH}-{i}.zst"):
            if "[%eval" not in text:
                continue
            g = parse(text)
            if g is None or g["site"] not in sites:
                continue
            record = asdict(extract_game(text))
            if record["site"] != g["site"] or record["clock"] != g["clock"]:
                raise ValueError("Different annotation replay")
            found.add(g["site"])
            picks = [
                p
                for p in plies(g["site"], len(g["moves"]))
                if record["eval_cp"][p - 1] is not None or record["mate_in"][p - 1] is not None
            ]
            if picks:
                rows.append(
                    pl.DataFrame(game_rows(record, picks)).with_columns(site=pl.lit(g["site"]))
                )
    if found != sites:
        raise ValueError("Missing annotated game")
    return pl.concat(rows, how="vertical_relaxed")


def replace_evals(f, info):
    keys = ["site", "ply_index"]
    fields = [
        k
        for k in info.columns
        if k.startswith("ev_") or k in ("eval_scalar", "is_mate", "mate_sign", "mate_moves")
    ]
    original = f.join(info.select(keys), on=keys, how="semi", maintain_order="left")
    new = original.drop(fields).join(
        info.select(keys + fields), on=keys, validate="1:1", maintain_order="left"
    )
    if len(new) != len(info) or not original.select(keys).equals(new.select(keys)):
        raise ValueError("Position join failed")
    if "result" in info.columns:
        check = original.join(info.select(*keys, "result"), on=keys)
        if not check["result"].equals(check["result_right"]):
            raise ValueError("Mismatched mover")
    return original, align(new)


def mate_distance(engine, row):
    # The policy cache collapses forced mates. Recover their distances with the verified build.
    engine.send(f"ucinewgame\nposition fen {row['fen']}\ngo depth 12")
    lines = {}
    for line in engine.read_until("bestmove"):
        if line.startswith("bestmove"):
            break
        if line.startswith("info depth 12 ") and (m := LINE.search(line)):
            lines[int(m[1])] = (m[4], m[2], int(m[3]))
    sequence = [lines[i] for i in sorted(lines)]
    if [[move, scalar(kind, n)] for move, kind, n in sequence] != row["moves"]:
        raise ValueError("Native and WebAssembly lines differ")
    return abs(sequence[0][2])


def wasm(f):
    rows = records("browser")
    values = []
    with Search(16) as sf:
        sf.send("setoption name MultiPV value 20\nsetoption name Use NNUE value false")
        for r in rows:
            score = max(v for _, v in r["moves"])
            mate = abs(score) == 10000
            if score != r["moves"][0][1]:
                raise ValueError("Out of order candidates")
            values.append(
                dict(
                    site=r["site"],
                    fen=r["fen"],
                    ply_index=r["ply"],
                    eval_scalar=score,
                    ev_cp=float(np.clip(score, -EVAL_CLAMP_CP, EVAL_CLAMP_CP)),
                    is_mate=int(mate),
                    mate_sign=float(np.sign(score)) if mate else 0.0,
                    mate_moves=float(mate_distance(sf, r)) if mate else float("nan"),
                )
            )
    info = pl.DataFrame(values)
    if len(info.join(f, on=["site", "fen", "ply_index"], how="semi")) != len(rows):
        raise ValueError("WebAssembly decisions misaligned")
    return replace_evals(f, info)


def compare_inputs(pair, models):
    old, new = pair
    y = new["result"].to_numpy()

    def predict(f):
        return {"v4": tree4(f), "v6": v6(models["v6"], f)[0], "v61": forecasts(models["v61"], f)[0]}

    before, after = predict(old), predict(new)
    out = {k: compare(new, y, before[k], after[k]) for k in after}
    for name in ("v6", "v61"):
        out["v4_to_" + name] = compare(new, y, after["v4"], after[name])
        if new["tagged"].all():
            table = diagnose(new, after["v4"], after[name])["tagged"]
            out[name + "_gaps"] = {
                key: table[key] for key in ("wide", "within_250") if key in table
            }
    out["v6_to_v61"] = compare(new, y, after["v6"], after["v61"])
    return out


def checks(broad, deep, models):
    tagged = broad.filter(pl.col("tagged") & ~pl.col("flagged"))
    a = annotations(set(tagged["site"]))
    return dict(
        tagged_rows=len(tagged),
        annotated=compare_inputs(replace_evals(tagged, a), models),
        wasm_current=compare_inputs(wasm(deep.filter(~pl.col("flagged"))), models),
    )
