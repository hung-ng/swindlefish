"""Replay the browser models in WASM without sending outcomes or played moves to the app."""

import json
import subprocess
from pathlib import Path

import chess
import polars as pl
from candidate_sample import (
    COUNT,
    POLICY,
    ROOT,
    WINDOWS,
    decisions,
    digest,
    eligible,
    identity,
    inputs,
    read,
    select,
    validate,
)
from clock_v62 import MODEL as SHORT
from maia_v62 import SPECIAL
from next_score import MODEL

SCRIPT = Path("app/candidate/score.mjs")
CACHE = ROOT / "predictions.json"
CHECKS = [
    dict(
        history=[fen],
        stm=1750,
        opp=1200,
        moves=sorted(m.uci() for m in chess.Board(fen).legal_moves),
    )
    for fen in SPECIAL
]


def load():
    prior = validate()
    frames, rows, people = [], [], {}
    for i in range(WINDOWS):
        table, path = ROOT / f"{i}.parquet", ROOT / f"{i}.jsonl"
        meta = json.loads((ROOT / f"{i}.json").read_text())
        if meta != dict(inputs=inputs(i), table=digest(table), policy=digest(path)):
            raise ValueError("Changed search")
        frame = pl.read_parquet(table)
        expected = []
        with path.open() as stream:
            for index, text in enumerate(read(ROOT / f"{i}.zst")):
                game = eligible(text)
                site = game["site"]
                people[site] = (game["white_id"], game["black_id"])
                plies, pick = select(game, index)
                expected.extend((site, p, p == pick) for p in plies)
                if index >= POLICY:
                    continue
                for decision in decisions(game):
                    row = json.loads(next(stream))
                    moves = decision["x"]["moves"]
                    choices = [r[0] for r in row["sf"]]
                    if (
                        row["x"] != decision["x"]
                        or row["played"] != decision["played"]
                        or row["game"] != identity(site)
                        or len(set(choices)) != len(choices)
                        or len(choices) != min(20, len(moves))
                        or not set(choices).issubset(moves)
                    ):
                        raise ValueError("Changed decision")
                    rows.append(row)
            if next(stream, None) is not None:
                raise ValueError("Extra decision")
        if frame.select("site", "ply_index", "general").rows() != expected:
            raise ValueError("Changed clock selection")
        frames.append(frame)
    if len(people) != WINDOWS * COUNT:
        raise ValueError("Incomplete roster")
    return prior, pl.concat(frames, how="vertical_relaxed"), rows, people


def sources():
    files = [ROOT / f"{i}.json" for i in range(WINDOWS)]
    files += [
        Path(__file__).resolve().relative_to(Path.cwd()),
        ROOT / "maia3.onnx",
        Path("app/.env.trial"),
        Path("app/package-lock.json"),
        Path("docs/next-time.json"),
        Path("docs/next-warning.json"),
    ]
    for pattern in [
        "app/candidate/bridge.ts",
        "app/candidate/calibration.ts",
        "app/candidate/build.mjs",
        "app/candidate/score.mjs",
        "app/candidate/policy.mjs",
        "app/candidate/worker3.mjs",
        "app/src/model/*.ts",
        "app/src/model/modelV61.json",
        "app/src/model/modelClockV62.json",
        "app/src/model/maiaRisk.json",
        "app/src/review/*.ts",
        "data/v62/maia/*.onnx",
        "data/v62/maia/node_modules/onnxruntime-web/dist/ort.wasm.min.mjs",
        "data/v62/maia/node_modules/onnxruntime-web/dist/ort-wasm-simd-threaded.*",
        "research/scripts/maia_v62.mjs",
    ]:
        files.extend(p for p in sorted(Path().glob(pattern)) if p.is_file())
    return {str(p): digest(p) for p in files}


def payload(frame, rows):
    trees = [MODEL[name] for name in ("score", "draw", "flag")]
    trees.append(json.loads(SHORT.read_text())["tree"])
    fields = {k for tree in trees for k in tree["features"]}
    fields.update(
        [
            "fen",
            "eval_scalar",
            "is_mate",
            "mate_moves",
            "stm_rating",
            "opp_rating",
            "base_seconds",
            "increment",
            "ply",
            "stm_clock",
            "opp_clock",
        ]
    )
    if fields.intersection({"played", "site", "result", "flagged"}):
        raise ValueError("Unexpected predictor input")
    return dict(
        clocks=json.loads(frame.select(sorted(fields)).write_json()),
        turns=[dict(x=r["x"], sf=r["sf"]) for r in rows],
        special=CHECKS,
    )


def run():
    prior, frame, rows, _ = load()
    print("Earlier IDs, clock turns, decisions:", prior, len(frame), len(rows), flush=True)
    stamp = sources()
    result = subprocess.run(
        ["node", "candidate/score.mjs"],
        cwd="app",
        text=True,
        check=True,
        input=json.dumps(payload(frame, rows), allow_nan=False),
        stdout=subprocess.PIPE,
    )
    predictions = json.loads(result.stdout)
    if len(predictions["predictions"]) != len(rows) or len(predictions["scores"]) != len(frame):
        raise ValueError("Incomplete forecasts")
    if stamp != sources():
        raise ValueError("Replay inputs changed")
    CACHE.write_text(result.stdout)
    (ROOT / "replay.json").write_text(json.dumps(dict(inputs=stamp, output=digest(CACHE))))
    print("Saved", CACHE)


if __name__ == "__main__":
    run()
