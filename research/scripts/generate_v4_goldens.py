"""Curve v4: export the tree model for the app and write its goldens.

Writes two files under `app/src/model/`:

- `modelV4.json`: the trees (`winprob/trees.py` format), floats rounded to
  `ROUND_DIGITS` significant digits. This file is the artifact; every golden is
  computed from it, not from the pickle.
- `goldensV4.json`: `--n-games` validation games rebuilt as PGN text (moves, evals,
  clocks, headers), and for every eligible ply the expected history features, the
  v3.4 logit and the v4 logit after the mate guard. The app parses the PGN with its
  own parser, so the goldens pin the whole chain from PGN to score.

Run from the repo root:
    uv run python research/scripts/generate_v4_goldens.py --model data/v4_models/deploy_big.pkl \
        --games 'data/games_v4/2026-0[3-4]_p0375.parquet'
"""

from __future__ import annotations

import argparse
import glob
import json
import pickle
import sys
from pathlib import Path

import chess
import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_history_rows import mate_level_rows, reference_logits  # noqa: E402

from swindlefish.winprob.history import FEATURE_NAMES, eligible_plies, game_rows  # noqa: E402
from swindlefish.winprob.trees import export_model, guard_mate, predict_logit  # noqa: E402

MODEL_OUT = Path("app/src/model/modelV4.json")
GOLDENS_OUT = Path("app/src/model/goldensV4.json")
REPORT = Path("data/v34_report.json")
ROUND_DIGITS = 9
SEED = 0


def _clock(seconds: float) -> str:
    s = int(round(seconds))
    return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def to_pgn(game: dict) -> str:
    result = {1.0: "1-0", 0.0: "0-1", 0.5: "1/2-1/2"}[float(game["white_score"])]
    headers = {
        "Event": "Rated game",
        "Site": game["site"],
        "White": "white",
        "Black": "black",
        "Result": result,
        "WhiteElo": str(game["white_elo"]),
        "BlackElo": str(game["black_elo"]),
        "TimeControl": f"{game['base_seconds']}+{game['increment']}",
        "Termination": game["termination"],
    }
    if game["white_title"]:
        headers["WhiteTitle"] = game["white_title"]
    if game["black_title"]:
        headers["BlackTitle"] = game["black_title"]
    board = chess.Board()
    parts = []
    for j, uci in enumerate(game["moves"]):
        move = chess.Move.from_uci(uci)
        san = board.san(move)
        board.push(move)
        number = f"{j // 2 + 1}. " if j % 2 == 0 else f"{j // 2 + 1}... "
        annotations = []
        if game["eval_cp"][j] is not None:
            annotations.append(f"[%eval {game['eval_cp'][j] / 100:.2f}]")
        elif game["mate_in"][j] is not None:
            annotations.append(f"[%eval #{game['mate_in'][j]}]")
        annotations.append(f"[%clk {_clock(game['clock'][j])}]")
        parts.append(f"{number}{san} {{ {' '.join(annotations)} }}")
    head = "\n".join(f'[{k} "{v}"]' for k, v in headers.items())
    return f"{head}\n\n{' '.join(parts)} {result}\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--games", required=True)
    parser.add_argument("--n-games", type=int, default=24)
    args = parser.parse_args()

    entry = pickle.load(args.model.open("rb"))
    model, features = entry["model"], tuple(entry["features"])
    exported = export_model(model, features, digits=ROUND_DIGITS)
    report = json.loads(REPORT.read_text())

    games = pl.concat([pl.read_parquet(p) for p in sorted(glob.glob(args.games))])
    # Spread the sample over time controls: one draw per (base, increment) first.
    games = games.sample(fraction=1.0, shuffle=True, seed=SEED)
    picked, seen_tc = [], set()
    for game in games.iter_rows(named=True):
        tc = (game["base_seconds"], game["increment"])
        if tc not in seen_tc or len(picked) >= args.n_games // 2:
            seen_tc.add(tc)
            picked.append(game)
        if len(picked) >= args.n_games:
            break

    cases, worst_vs_sklearn = [], 0.0
    for game in picked:
        plies = eligible_plies(game["eval_cp"], game["mate_in"])
        rows = game_rows(game, plies)
        frame = pl.DataFrame(rows)
        v34, _ = reference_logits(frame, report)
        frame = frame.with_columns(pl.Series("v34_logit", v34))
        # Keep exact history fixtures, but score with the storage precision of build_history_rows.
        stored = frame.with_columns(*(pl.col(k).cast(pl.Float32) for k in FEATURE_NAMES))
        x = stored.select(features).to_numpy().astype(np.float64)
        logits = predict_logit(exported, x)
        worst_vs_sklearn = max(
            worst_vs_sklearn, float(np.abs(logits - model.decision_function(x)).max())
        )
        # The app applies the mate guard, so the expected logit does too.
        mate = frame["is_mate"].to_numpy() == 1
        if mate.any():
            level = mate_level_rows(stored.filter(pl.Series(mate)), report)
            level_logits = predict_logit(exported, level.select(features).to_numpy())
            sign = np.sign(frame["eval_scalar"].to_numpy()[mate])
            logits[mate] = guard_mate(logits[mate], level_logits, sign)
        cases.append(
            {
                "pgn": to_pgn(game | {"site": "https://lichess.org/fixture4"}),
                "plies": plies,
                "features": {
                    name: [None if np.isnan(v) else v for v in frame[name].to_list()]
                    for name in (*FEATURE_NAMES, "v34_logit")
                    if name in frame.columns
                },
                "eval_scalar": frame["eval_scalar"].to_list(),
                "is_mate": frame["is_mate"].to_list(),
                "logit": logits.tolist(),
            }
        )

    MODEL_OUT.write_text(json.dumps(exported, separators=(",", ":")))
    GOLDENS_OUT.write_text(
        json.dumps({"model_features": list(features), "cases": cases}, separators=(",", ":"))
    )
    print(
        f"{len(exported['trees'])} trees, {MODEL_OUT.stat().st_size / 1e6:.2f} MB; "
        f"{len(cases)} games, {sum(len(c['plies']) for c in cases)} plies; "
        f"rounded vs sklearn max |logit diff| {worst_vs_sklearn:.2e}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
