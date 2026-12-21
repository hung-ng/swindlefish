"""Pre-registered one-move human look-ahead probe.

Follows `data/lookahead_prereg.json` exactly, with the Stockfish 19 engine
amendment in `data/lookahead_prereg_amendment.json`. Nothing here may change a
threshold, the sample, the split, or a feature definition.

Question: does a one-move human look-ahead feature (Stockfish depth 12, MultiPV 20
post-move win-probabilities weighted by the Maia-1 policy) improve the held-out
log-loss of the 14-feature win-probability curve?

Two phases, both in this script:

    uv run python research/scripts/lookahead_probe.py search    # checkpointed, resumable
    uv run python research/scripts/lookahead_probe.py analyse   # fits, bootstrap, gate

The search refuses to continue once its projected total runtime exceeds the
`--max-hours` budget (3 h by default), and it stops every engine it starts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import multiprocessing.util
import re
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import chess
import numpy as np
import polars as pl

from swindlefish.data.schema import MATE_CP
from swindlefish.engines.base import UCIEngine
from swindlefish.engines.maia import MaiaPool, nearest_maia_rating
from swindlefish.engines.stockfish import parse_pv_info_line
from swindlefish.winprob.fit import build_features, fit, log_loss, predict, split_by_game

PREREG = Path("data/lookahead_prereg.json")
AMENDMENT = Path("data/lookahead_prereg_amendment.json")
INPUT = Path("data/narrowness_sample.parquet")
CHECKPOINT = Path("data/lookahead_search_reset.jsonl")
REPORT = Path("data/lookahead_report_reset.json")

STOCKFISH = "/opt/homebrew/bin/stockfish"
EXPECTED_ENGINE = "Stockfish 19"
DEPTH = 12
MULTIPV = 20
HASH_MB = 64
WORKERS_MAX = 4
SANITY_DEPTH = 16
WP_SLOPE = 0.00368208
WP_CLIP = 1000.0
B_MARGIN = 0.05
MIN_ROWS = 20000
EXPECTED_GAMES = 309
EXPECTED_ROWS = 20007
GATE_FRACTION = 0.30
BOOT_RESAMPLES = 500
BOOT_SEED = 1

_BOUND = re.compile(r"\b(lowerbound|upperbound)\b")
_DEPTH = re.compile(r"\bdepth (\d+)\b")
# Same pattern MaiaEngine.policy uses; reused here so the raw (pre-renormalisation)
# mass can be recorded as an instrument check.
_MOVE_STATS_RE = re.compile(r"^info string\s+(\S+)\s+\(\s*\d+\s*\)\s+N:.*?\(P:\s*([\d.]+)%\)")


# --------------------------------------------------------------------------- sample


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def select_rows() -> pl.DataFrame:
    """The pre-registered aligned pilot selection, in (game_id, ply) order."""
    frame = pl.read_parquet(INPUT).filter(pl.col("is_pilot")).sort(["game_id", "ply"])
    frame = frame.with_columns(
        prev_eval=pl.col("eval_cp").shift(1).over("game_id"),
        prev_mate=pl.col("is_mate").shift(1).over("game_id"),
        prev_ply=pl.col("ply").shift(1).over("game_id"),
    )
    aligned = frame.filter(pl.col("prev_ply") == pl.col("ply") - 1).with_columns(
        pre_eval=-pl.col("prev_eval"), pre_mate=pl.col("prev_mate")
    )
    games = (
        aligned.group_by("game_id")
        .agg(n=pl.len(), rank=pl.col("sample_game_rank").first())
        .sort("rank")
        .with_columns(cum=pl.col("n").cum_sum())
    )
    keep = games.filter(pl.col("cum") - pl.col("n") < MIN_ROWS)["game_id"]
    selected = aligned.filter(pl.col("game_id").is_in(keep.implode()))
    games_n, rows_n = selected["game_id"].n_unique(), selected.height
    if (games_n, rows_n) != (EXPECTED_GAMES, EXPECTED_ROWS):
        raise SystemExit(
            f"selection drifted from the pre-registration: {games_n} games / {rows_n} rows, "
            f"expected {EXPECTED_GAMES} / {EXPECTED_ROWS}"
        )
    return selected


def check_preregistration() -> dict:
    prereg = json.loads(PREREG.read_text())
    amendment = json.loads(AMENDMENT.read_text())
    if prereg["sample"]["input_sha256"] != file_sha256(INPUT):
        raise SystemExit("input parquet hash differs from the pre-registration")
    search = prereg["search"]
    if (search["depth"], search["multipv"]) != (DEPTH, MULTIPV):
        raise SystemExit("depth / MultiPV differ from the pre-registration")
    if search["hash_mb_max"] < HASH_MB or search["workers_max"] < WORKERS_MAX:
        raise SystemExit("resource limits exceed the pre-registration")
    gate = prereg["gate"]
    if (gate["bootstrap_resamples"], gate["bootstrap_seed"]) != (BOOT_RESAMPLES, BOOT_SEED):
        raise SystemExit("bootstrap settings differ from the pre-registration")
    if not gate["thresholds_locked"]:
        raise SystemExit("pre-registration thresholds are not locked")
    return {"prereg": prereg, "amendment": amendment}


# --------------------------------------------------------------------------- engines


class Stockfish(UCIEngine):
    def __init__(self, command: str = STOCKFISH, deadline: float | None = None) -> None:
        # A longer deadline is only for retrying positions where MultiPV 20 explodes
        # (row 6715 reaches depth 10 after 100s); the search itself is unchanged.
        limits = {} if deadline is None else {"timeout": deadline, "deadline": deadline}
        super().__init__([command], options={"Threads": "1", "Hash": str(HASH_MB)}, **limits)

    def lines(self, fen: str, depth: int, multipv: int) -> tuple[list[list], int]:
        """Return `[[uci, cp, mate], ...]` in rank order (mover POV) and the depth seen."""
        self.set_option("MultiPV", str(multipv))
        self.send("ucinewgame")
        self.ready()
        self.send(f"position fen {fen}")
        self.send(f"go depth {depth}")
        output = self.read_until("bestmove")
        best: dict[int, tuple[int, list]] = {}
        for line in output:
            if not line.startswith("info") or _BOUND.search(line):
                continue
            parsed = parse_pv_info_line(line)
            if parsed is None:
                continue
            index, score, pv = parsed
            match = _DEPTH.search(line)
            line_depth = int(match.group(1)) if match else -1
            best[index] = (line_depth, [pv[0].uci(), score.cp, score.mate])
        ordered = [best[i] for i in sorted(best)]
        reached = min((d for d, _ in ordered), default=-1)
        return [row for _, row in ordered], reached


_ENGINE: Stockfish | None = None


def _close_worker() -> None:
    global _ENGINE
    if _ENGINE is not None:
        _ENGINE.close()
        _ENGINE = None


def _init_worker(deadline: float | None = None) -> None:
    global _ENGINE
    _ENGINE = Stockfish(deadline=deadline)
    # multiprocessing children skip `atexit`; Finalize runs in their exit path.
    multiprocessing.util.Finalize(None, _close_worker, exitpriority=10)


def _search_one(task: tuple[int, str]) -> dict:
    sample_row_id, fen = task
    assert _ENGINE is not None
    board = chess.Board(fen)
    multipv = min(MULTIPV, board.legal_moves.count())
    error = None
    for attempt in range(2):
        try:
            lines, reached = _ENGINE.lines(fen, DEPTH, multipv)
            if len(lines) != multipv:
                raise RuntimeError(f"expected {multipv} lines, got {len(lines)}")
            return {
                "sample_row_id": sample_row_id,
                "engine": _ENGINE.identity,
                "multipv": multipv,
                "depth": reached,
                "lines": lines,
                "error": None,
            }
        except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
            error = f"{type(exc).__name__}: {exc}"
            if attempt == 0:
                _ENGINE.restart()
    return {"sample_row_id": sample_row_id, "error": error}


def maia_policy(pool: MaiaPool, fen: str, rating: int) -> tuple[list[list], float]:
    """Full legal-move Maia policy, renormalised, plus the raw mass before it."""
    board = chess.Board(fen)
    engine = pool.engine(rating)
    engine.send("ucinewgame")
    engine.ready()
    engine.send(f"position fen {fen}")
    engine.send("go nodes 1")
    raw: dict[str, float] = {}
    for line in engine.read_until("bestmove"):
        match = _MOVE_STATS_RE.match(line)
        if match is None or match.group(1) == "node":
            continue
        # lc0 writes castling as king-takes-rook (e1h1). `parse_uci` maps that to the
        # standard e1g1 so it keys the same move Stockfish reports.
        try:
            move = board.parse_uci(match.group(1))
        except ValueError:
            continue
        raw[move.uci()] = float(match.group(2)) / 100.0
    legal = [move.uci() for move in board.legal_moves]
    total = sum(raw.values())
    if total <= 0 or set(raw) != set(legal):
        raise RuntimeError(
            f"Maia policy keys {sorted(set(raw) ^ set(legal))} differ from the legal moves"
        )
    return [[uci, raw[uci] / total] for uci in legal], total


# --------------------------------------------------------------------------- search


def load_checkpoint() -> dict[int, dict]:
    rows: dict[int, dict] = {}
    if CHECKPOINT.exists():
        for line in CHECKPOINT.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                rows[int(row["sample_row_id"])] = row
    return rows


def run_search(args: argparse.Namespace) -> int:
    check_preregistration()
    if args.workers < 1 or args.workers > WORKERS_MAX:
        raise SystemExit(f"--workers must be 1..{WORKERS_MAX}")
    selected = select_rows()
    done = {k: v for k, v in load_checkpoint().items() if v.get("error") is None}
    if CHECKPOINT.exists() and len(done) != len(load_checkpoint()):
        CHECKPOINT.write_text("".join(json.dumps(v) + "\n" for v in done.values()))

    meta = {
        int(r["sample_row_id"]): (str(r["fen"]), nearest_maia_rating(int(r["stm_rating"])))
        for r in selected.select("sample_row_id", "fen", "stm_rating").iter_rows(named=True)
    }
    tasks = [(sid, fen) for sid, (fen, _) in meta.items() if sid not in done]
    if args.limit:
        tasks = tasks[: args.limit]
    print(f"{len(meta):,} rows, {len(done):,} resumed, {len(tasks):,} pending", file=sys.stderr)
    if not tasks:
        return 0

    remaining_total = len(meta) - len(done)
    started = time.monotonic()
    budget = args.max_hours * 3600.0
    with (
        MaiaPool() as pool,
        ProcessPoolExecutor(
            max_workers=args.workers, initializer=_init_worker, initargs=(args.deadline,)
        ) as executor,
        CHECKPOINT.open("a") as sink,
    ):
        try:
            for index, result in enumerate(executor.map(_search_one, tasks, chunksize=4), 1):
                sid = int(result["sample_row_id"])
                if result["error"] is None:
                    fen, rating = meta[sid]
                    try:
                        policy, raw_sum = maia_policy(pool, fen, rating)
                        result.update(
                            maia_rating=rating,
                            maia_engine=pool.engine(rating).identity,
                            policy=policy,
                            policy_raw_sum=raw_sum,
                        )
                    except (OSError, RuntimeError, TimeoutError) as exc:
                        result = {"sample_row_id": sid, "error": f"maia {exc}"}
                sink.write(json.dumps(result, separators=(",", ":")) + "\n")
                sink.flush()
                if index == args.estimate_after or index % 1000 == 0:
                    elapsed = time.monotonic() - started
                    projected = elapsed / index * remaining_total
                    print(
                        f"  {index:,}/{len(tasks):,}  {index / elapsed:.2f}/s  "
                        f"projected total {projected / 3600:.2f} h",
                        file=sys.stderr,
                    )
                    if index == args.estimate_after and projected > budget:
                        executor.shutdown(wait=True, cancel_futures=True)
                        print(
                            f"STOP: projected {projected / 3600:.2f} h exceeds "
                            f"{args.max_hours} h budget",
                            file=sys.stderr,
                        )
                        return 2
        except BaseException:
            executor.shutdown(wait=True, cancel_futures=True)
            raise
    elapsed = time.monotonic() - started
    print(f"searched {len(tasks):,} rows in {elapsed / 60:.1f} min", file=sys.stderr)
    return 0


# --------------------------------------------------------------------------- analysis


def win_probability(cp: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-WP_SLOPE * np.clip(cp, -WP_CLIP, WP_CLIP)))


def line_cp(cp: int | None, mate: int | None) -> int:
    if cp is not None:
        return int(cp)
    assert mate is not None
    return MATE_CP if mate > 0 else -MATE_CP


def lookahead_features(record: dict) -> tuple[float, float, float]:
    """`(logit E[wp], SD[wp], mass within 0.05 of best)` under the Maia policy."""
    searched = {
        uci: float(win_probability(np.array([line_cp(cp, mate)]))[0])
        for uci, cp, mate in record["lines"]
    }
    worst = min(searched.values())
    best = max(searched.values())
    moves = [uci for uci, _ in record["policy"]]
    p = np.array([prob for _, prob in record["policy"]])
    wp = np.array([searched.get(uci, worst) for uci in moves])
    mean = float(p @ wp)
    sd = math.sqrt(max(float(p @ (wp - mean) ** 2), 0.0))
    near_best = float(p[wp >= best - B_MARGIN].sum())
    return math.log(mean / (1.0 - mean)), sd, near_best


def cluster_bootstrap(y, gid, test, p_base, p_new, seed=BOOT_SEED, reps=BOOT_RESAMPLES):
    """Game-clustered bootstrap of mean per-row LL(new) - LL(base) on the test rows."""
    eps = 1e-12

    def row_ll(p):
        q = np.clip(p, eps, 1.0 - eps)
        return -(y * np.log(q) + (1.0 - y) * np.log(1.0 - q))

    delta = (row_ll(p_new) - row_ll(p_base))[test]
    games = (
        pl.DataFrame({"g": gid[test], "d": delta})
        .group_by("g")
        .agg(d=pl.col("d").sum(), n=pl.len())
    )
    ds, ns = games["d"].to_numpy(), games["n"].to_numpy().astype(np.float64)
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(reps):
        pick = rng.integers(0, len(ds), len(ds))
        draws.append(ds[pick].sum() / ns[pick].sum())
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return float(delta.mean()), float(lo), float(hi)


def sanity_depth16(records: dict[int, dict], selected: pl.DataFrame) -> list[dict]:
    """Fresh depth-16 search on three seeded rows whose depth-12 top line is |cp| >= 50.

    The |cp| floor keeps the sign comparison meaningful; a 0.1-pawn position can flip
    sign between depths without anything being wrong with the instrument.
    """
    ids = sorted(
        sid
        for sid, rec in records.items()
        if abs(line_cp(rec["lines"][0][1], rec["lines"][0][2])) >= 50
    )
    picks = np.random.default_rng(0).choice(ids, size=3, replace=False).tolist()
    fens = dict(selected.select("sample_row_id", "fen").iter_rows())
    out = []
    engine = Stockfish()
    try:
        for sid in picks:
            top12 = records[sid]["lines"][0]
            lines, reached = engine.lines(fens[sid], SANITY_DEPTH, 1)
            top16 = lines[0]
            cp12, cp16 = line_cp(top12[1], top12[2]), line_cp(top16[1], top16[2])
            out.append(
                {
                    "sample_row_id": int(sid),
                    "fen": fens[sid],
                    "depth12_top": top12,
                    "depth16_top": top16,
                    "depth16_reached": reached,
                    "sign_agrees": bool(np.sign(cp12) == np.sign(cp16)),
                }
            )
    finally:
        engine.close()
    return out


def run_analysis(args: argparse.Namespace) -> int:
    started = time.monotonic()
    locked = check_preregistration()
    selected = select_rows()
    records = {k: v for k, v in load_checkpoint().items() if v.get("error") is None}
    missing = set(selected["sample_row_id"].to_list()) - set(records)
    dropped = set(args.drop_row)
    if missing - dropped:
        raise SystemExit(f"search incomplete: {sorted(missing - dropped)} missing")
    # Rows named with --drop-row are removed from every model alike, so all five fits
    # still share one row set. Each drop is recorded in the report as a deviation.
    deviations = [
        {
            "sample_row_id": sid,
            "game_id": int(selected.filter(pl.col("sample_row_id") == sid)["game_id"][0]),
            "reason": args.drop_reason,
        }
        for sid in sorted(dropped)
    ]
    selected = selected.filter(~pl.col("sample_row_id").is_in(sorted(dropped)))

    ids = selected["sample_row_id"].to_numpy()
    feats = np.array([lookahead_features(records[int(sid)]) for sid in ids])
    policy_sums = np.array([sum(p for _, p in records[int(sid)]["policy"]) for sid in ids])
    raw_sums = np.array([records[int(sid)]["policy_raw_sum"] for sid in ids])
    depths = np.array([records[int(sid)]["depth"] for sid in ids])
    engines = sorted({records[int(sid)]["engine"] for sid in ids})
    maia_engines = sorted({records[int(sid)]["maia_engine"] for sid in ids})
    maia_ratings = Counter(int(records[int(sid)]["maia_rating"]) for sid in ids)

    col = lambda name: selected[name].to_numpy().astype(np.float64)  # noqa: E731
    y = col("result")
    gid = selected["game_id"].to_numpy()
    train, test = split_by_game(gid, test_fraction=0.2, seed=0)
    sr, orr, inc = col("stm_rating"), col("opp_rating"), col("increment")
    sc, oc = col("stm_clock") + 40.0 * inc, col("opp_clock") + 40.0 * inc

    x_control = build_features(
        col("pre_eval"), sr, orr, sc, oc, selected["pre_mate"].to_numpy().astype(bool)
    )
    x_oracle = build_features(
        col("eval_cp"), sr, orr, sc, oc, selected["is_mate"].to_numpy().astype(bool)
    )
    designs = {
        "control": x_control,
        "oracle": x_oracle,
        "A": np.column_stack([x_control, feats[:, 0], feats[:, 1]]),
        "B": np.column_stack([x_control, feats[:, 2]]),
        "C": np.column_stack([x_control, feats]),
    }
    preds, results = {}, {}
    for name, design in designs.items():
        coef, intercept = fit(design[train], y[train])
        preds[name] = predict(design, coef, intercept)
        results[name] = {
            "test_log_loss": log_loss(y[test], preds[name][test]),
            "train_log_loss": log_loss(y[train], preds[name][train]),
            "n_features": int(design.shape[1]),
            "added_coefficients": [float(c) for c in coef[x_control.shape[1] :]],
        }
    for name in ("oracle", "A", "B", "C"):
        mean, lo, hi = cluster_bootstrap(y, gid, test, preds["control"], preds[name])
        results[name]["delta_vs_control"] = mean
        results[name]["ci95_delta_vs_control"] = [lo, hi]

    oracle_gain = results["control"]["test_log_loss"] - results["oracle"]["test_log_loss"]
    c_gain = results["control"]["test_log_loss"] - results["C"]["test_log_loss"]
    fraction = c_gain / oracle_gain if oracle_gain > 0 else float("nan")
    c_upper = results["C"]["ci95_delta_vs_control"][1]
    cond_fraction = bool(oracle_gain > 0 and c_gain >= GATE_FRACTION * oracle_gain)
    cond_ci = bool(c_upper < 0)

    depth16 = sanity_depth16(records, selected)
    sanity = {
        "oracle_beats_control": bool(oracle_gain > 0),
        "depth16_sign_checks": depth16,
        "depth16_all_agree": all(row["sign_agrees"] for row in depth16),
        "maia_policy_sum_max_abs_error": float(np.max(np.abs(policy_sums - 1.0))),
        "maia_policies_sum_to_1": bool(np.max(np.abs(policy_sums - 1.0)) < 1e-9),
        "maia_raw_mass_range": [float(raw_sums.min()), float(raw_sums.max())],
        "search_depth_min": int(depths.min()),
        "all_lines_at_depth_12": bool((depths == DEPTH).all()),
    }
    if not (
        sanity["oracle_beats_control"]
        and sanity["depth16_all_agree"]
        and sanity["maia_policies_sum_to_1"]
    ):
        verdict = "INVALID"
    else:
        verdict = "PASS" if cond_fraction and cond_ci else "FAIL"

    report = {
        "experiment": locked["prereg"]["experiment"],
        "preregistration": str(PREREG),
        "amendment": locked["amendment"],
        "deviations": deviations,
        "engines": {
            "stockfish": engines,
            "maia_lc0": maia_engines,
            "stockfish_hash_mb": HASH_MB,
            "stockfish_threads": 1,
            "maia_nodes": 1,
            "maia_networks_used": {str(r): n for r, n in sorted(maia_ratings.items())},
        },
        "counts": {
            "games": int(np.unique(gid).size),
            "rows": int(len(y)),
            "train_games": int(np.unique(gid[train]).size),
            "test_games": int(np.unique(gid[test]).size),
            "train_rows": int(train.sum()),
            "test_rows": int(test.sum()),
        },
        "log_loss": results,
        "oracle_gain": oracle_gain,
        "C_gain": c_gain,
        "C_fraction_of_oracle_gain": fraction,
        "gate": {
            "candidate": "C",
            "condition_fraction_ge_0.30": cond_fraction,
            "condition_ci_upper_lt_0": cond_ci,
            "C_ci95_upper": c_upper,
            "verdict": verdict,
        },
        "sanity": sanity,
        "feature_summary": {
            "logit_expected_wp": [float(np.percentile(feats[:, 0], q)) for q in (5, 50, 95)],
            "sd_wp": [float(np.percentile(feats[:, 1], q)) for q in (5, 50, 95)],
            "mass_near_best": [float(np.percentile(feats[:, 2], q)) for q in (5, 50, 95)],
        },
        "search_runtime_minutes": args.search_minutes,
        "analysis_runtime_seconds": round(time.monotonic() - started, 1),
        "artifacts": [
            str(PREREG),
            str(AMENDMENT),
            str(CHECKPOINT),
            str(REPORT),
            "research/scripts/lookahead_probe.py",
        ],
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("log_loss", "gate", "sanity", "counts")}, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="phase", required=True)
    search = sub.add_parser("search")
    search.add_argument("--workers", type=int, default=WORKERS_MAX)
    search.add_argument("--limit", type=int, default=0, help="search at most this many rows")
    search.add_argument("--estimate-after", type=int, default=200)
    search.add_argument("--max-hours", type=float, default=3.0)
    search.add_argument(
        "--deadline", type=float, default=None, help="seconds per search (retries only)"
    )
    analyse = sub.add_parser("analyse")
    analyse.add_argument("--search-minutes", type=float, default=None)
    analyse.add_argument("--drop-row", type=int, action="append", default=[])
    analyse.add_argument("--drop-reason", default="")
    args = parser.parse_args()
    return run_search(args) if args.phase == "search" else run_analysis(args)


if __name__ == "__main__":
    raise SystemExit(main())
