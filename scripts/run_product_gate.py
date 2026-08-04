"""Run the pre-registered product gate — plan 013 §7.

Three criteria, fixed **before** the product was built, that must reproduce on a
Lichess month never used in fitting. Passing them is the stated precondition for
any public accuracy claim; the claims currently written into
`web/review/README.md` and `web/review/src/model/coefficients.ts` are held-out
*by game*, and this asks the harder question — does the curve survive a month the
fit has never seen?

    1. Calibration holds off-corpus: fitted-curve reliability within +/-3pp per
       decile (ADR 001's own bar).
    2. Correctness where we differ: in the >=10pp disagreement region against the
       Lichess formula, fitted log-loss beats the Lichess formula. The gate only
       requires *winning*, not repeating the current 0.581-vs-1.017 margin.
    3. Narrowness gradient reproduces: on fresh winning positions, throw rate at
       k <= 3 is >=5x the rate at k >= 12, with n >= 300 per group.

Criterion 4 is a house rule rather than a measurement, and it is why the numbers
in §3 can be trusted: **any criterion failing means fixing or narrowing the
claim and re-running on another fresh month. The claim that failed never ships.**
This script therefore reports `PASS`/`FAIL` per criterion and exits non-zero if
any fail — it must never be made to "mostly pass".

The fit used positions from the ADR 001 extraction and moves from **2025-01**, so
`--source` must name a later month. That choice is deliberately not defaulted:
picking a month spends it as a fresh sample, and a default would make that
happen by accident.

Usage:
    # Criteria 1 and 2 only (no engine searches; minutes).
    uv run python scripts/run_product_gate.py \
        --source https://database.lichess.org/standard/lichess_db_standard_rated_2025-03.pgn.zst \
        --skip-narrowness

    # The whole gate. Criterion 3 needs ~15k depth-12 multipv-20 searches
    # (hours); it checkpoints, so re-running resumes rather than restarts.
    uv run python scripts/run_product_gate.py \
        --source https://database.lichess.org/standard/lichess_db_standard_rated_2025-03.pgn.zst

Data is streamed, never downloaded: `data/stream.py` decodes zstd frames
incrementally over HTTP, so a month costs bandwidth and time but almost no disk.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import chess
import numpy as np
import polars as pl

from swindlefish.cache import EvalCache
from swindlefish.engines.stockfish import StockfishEngine
from swindlefish.winprob.baselines import LichessFormula
from swindlefish.winprob.fit import log_loss, max_calibration_error, reliability
from swindlefish.winprob.model import FittedWinProb

# --- Pre-registered constants. Changing any of these changes what is being
# --- tested, so they are named here rather than inlined at their use sites.

#: Criterion 1: ADR 001's own calibration bar, in percentage points.
CALIBRATION_TOLERANCE_PP = 3.0

#: Criterion 2: how far the two curves must diverge for a position to count as
#: being in the "disagreement region" the product's claim is about.
DISAGREEMENT_PP = 10.0

#: Criterion 3, from §3b. A position is "winning" at best cp >= +300; a candidate
#: "preserves the win" at >= +150cp, side-to-move view; the badge fires at k <= 3.
WIN_THRESHOLD_CP = 300
HOLD_THRESHOLD_CP = 150
NARROW_MAX_K = 3
WIDE_MIN_K = 12

#: Criterion 3's required effect size and per-group sample floor.
REQUIRED_THROW_RATIO = 5.0
MIN_GROUP_N = 300

#: The settings the narrowness evidence was measured at. Not tunable: §3b's
#: gradient is only meaningful at exactly these, which is the same reason the
#: shipped review searches at them.
SEARCH_DEPTH = 12
SEARCH_MULTIPV = 20

#: The month the fit consumed. Refused as a source so the gate cannot be run
#: against its own training data by a slip of the shell.
FIT_MONTH = "2025-01"


@dataclass
class Criterion:
    """One pre-registered check and its verdict."""

    number: int
    name: str
    passed: bool
    detail: str
    stats: dict = field(default_factory=dict)

    def render(self) -> str:
        mark = "PASS" if self.passed else "FAIL"
        return f"  [{mark}] {self.number}. {self.name}\n         {self.detail}"


def _fresh_month_or_die(source: str) -> None:
    """Refuse a source that the fit already consumed.

    A gate run against training data would look like a pass and mean nothing, and
    the mistake is a single wrong character in a URL.
    """
    if FIT_MONTH in source:
        raise SystemExit(
            f"refusing to run: --source names {FIT_MONTH}, which the fit consumed.\n"
            "The gate requires a month not used anywhere in fitting (pick any later one)."
        )


# --------------------------------------------------------------------------
# Criteria 1 and 2 — calibration and correctness, over evaluated positions.
# --------------------------------------------------------------------------


def _predict_all(model, frame: pl.DataFrame) -> np.ndarray:
    """Vector of predictions for a frame with the positions.parquet schema."""
    return np.fromiter(
        (
            model.predict(
                eval_cp=int(row["eval_cp"]),
                stm_rating=int(row["stm_rating"]),
                opp_rating=int(row["opp_rating"]),
                stm_clock=float(row["stm_clock"]),
                opp_clock=float(row["opp_clock"]),
                ply=int(row["ply"]),
                time_control=f"{int(row['base_seconds'])}+{int(row['increment'])}",
            )
            for row in frame.iter_rows(named=True)
        ),
        dtype=np.float64,
        count=frame.height,
    )


def check_calibration(fitted: np.ndarray, actual: np.ndarray) -> Criterion:
    """Criterion 1 — fitted-curve reliability within +/-3pp per decile."""
    curve = reliability(actual, fitted)
    error = max_calibration_error(curve)
    passed = error <= CALIBRATION_TOLERANCE_PP

    lines = [f"max |gap| = {error:.2f}pp against a {CALIBRATION_TOLERANCE_PP:.0f}pp bar"]
    lines.append("         decile  predicted  observed  gap(pp)      n")
    for i, (pred, obs, count) in enumerate(curve, start=1):
        lines.append(
            f"         {i:>6}  {pred:>9.3f}  {obs:>8.3f}  {(pred - obs) * 100:>+7.2f}  {count:>5,}"
        )

    return Criterion(
        number=1,
        name="Calibration holds off-corpus",
        passed=passed,
        detail="\n".join(lines),
        stats={"max_calibration_error_pp": error, "n": int(len(actual))},
    )


def check_disagreement(
    fitted: np.ndarray, lichess: np.ndarray, actual: np.ndarray
) -> Criterion:
    """Criterion 2 — fitted beats Lichess where the two disagree by >=10pp."""
    region = np.abs(fitted - lichess) >= (DISAGREEMENT_PP / 100.0)
    n_region = int(region.sum())

    if n_region == 0:
        return Criterion(
            number=2,
            name="Correctness where we differ",
            passed=False,
            detail=(
                f"no positions disagree by >={DISAGREEMENT_PP:.0f}pp, so the claim "
                "the product rests on is untestable on this month"
            ),
            stats={"n_region": 0},
        )

    fitted_loss = log_loss(actual[region], fitted[region])
    lichess_loss = log_loss(actual[region], lichess[region])
    passed = fitted_loss < lichess_loss

    share = n_region / len(fitted) * 100.0
    return Criterion(
        number=2,
        name="Correctness where we differ",
        passed=passed,
        detail=(
            f"disagreement >={DISAGREEMENT_PP:.0f}pp in {n_region:,} of {len(fitted):,} "
            f"positions ({share:.1f}%)\n"
            f"         fitted log-loss {fitted_loss:.4f} vs Lichess {lichess_loss:.4f} "
            f"— {'fitted wins' if passed else 'FITTED DOES NOT WIN'}"
        ),
        stats={
            "n_region": n_region,
            "share_pct": share,
            "fitted_log_loss": fitted_loss,
            "lichess_log_loss": lichess_loss,
        },
    )


# --------------------------------------------------------------------------
# Criterion 3 — the narrowness gradient.
# --------------------------------------------------------------------------


def _score_cp(score) -> int:
    """Side-to-move centipawns, with mate folded to a large finite magnitude.

    `Score.scalar` is a property, so this exists to keep the call sites readable
    rather than to add behaviour.
    """
    return score.scalar


def classify_position(
    board: chess.Board,
    played: chess.Move,
    candidates: list[tuple[chess.Move, object]],
) -> tuple[int, bool] | None:
    """Return `(k, threw)` for one winning position, or None if unusable.

    Reproduces §3b exactly:

    * `k` counts candidates at >= +150cp, side-to-move view.
    * "thrown" is the played move's eval < +150.
    * A played move absent from the multipv list counts as thrown **only** when
      the last candidate is itself below +150 — otherwise its true eval is
      unknown (it sits somewhere below the 20th candidate but possibly still
      winning), and §3b excluded those rows rather than guessing. 104 of 2,336
      were excluded on that rule.
    """
    if not candidates:
        return None

    best_cp = max(_score_cp(score) for _, score in candidates)
    if best_cp < WIN_THRESHOLD_CP:
        return None  # not a winning position; outside the probe

    k = sum(1 for _, score in candidates if _score_cp(score) >= HOLD_THRESHOLD_CP)

    played_score = next((s for m, s in candidates if m == played), None)
    if played_score is not None:
        return k, _score_cp(played_score) < HOLD_THRESHOLD_CP

    # Absent from the list: only decidable when the list bottoms out below the
    # hold threshold, since then everything outside it is worse still.
    worst_cp = min(_score_cp(score) for _, score in candidates)
    if worst_cp < HOLD_THRESHOLD_CP:
        return k, True
    return None  # genuinely unknown — excluded, as in §3b


def check_narrowness(rows: list[dict]) -> Criterion:
    """Criterion 3 — throw rate at k<=3 is >=5x the rate at k>=12, n>=300 each."""
    narrow = [r for r in rows if r["k"] <= NARROW_MAX_K]
    wide = [r for r in rows if r["k"] >= WIDE_MIN_K]

    n_narrow, n_wide = len(narrow), len(wide)
    narrow_rate = sum(r["threw"] for r in narrow) / n_narrow if n_narrow else 0.0
    wide_rate = sum(r["threw"] for r in wide) / n_wide if n_wide else 0.0

    enough = n_narrow >= MIN_GROUP_N and n_wide >= MIN_GROUP_N
    # A zero wide rate makes the ratio infinite; §3b's own wide tercile hit zero
    # throws, and "cleared unboundedly" is a pass, not a division error.
    if wide_rate == 0.0:
        ratio = float("inf") if narrow_rate > 0 else 0.0
    else:
        ratio = narrow_rate / wide_rate

    passed = enough and ratio >= REQUIRED_THROW_RATIO

    detail = [
        f"k<=3:  n={n_narrow:,}  threw {narrow_rate:.1%}",
        f"         k>=12: n={n_wide:,}  threw {wide_rate:.1%}",
        f"         ratio {ratio:.2f}x against a {REQUIRED_THROW_RATIO:.0f}x bar; "
        f"n>={MIN_GROUP_N} per group: {'met' if enough else 'NOT MET'}",
    ]
    if not enough:
        detail.append("         (an underpowered group is a fail, not a near-miss)")

    return Criterion(
        number=3,
        name="Narrowness gradient reproduces",
        passed=passed,
        detail="\n".join(detail),
        stats={
            "n_narrow": n_narrow,
            "n_wide": n_wide,
            "narrow_throw_rate": narrow_rate,
            "wide_throw_rate": wide_rate,
            "ratio": ratio if ratio != float("inf") else None,
            "n_classified": len(rows),
        },
    )


def gather_narrowness(
    moves: pl.DataFrame, checkpoint: Path, *, engine_command: str
) -> list[dict]:
    """Search fresh positions until both k-groups clear their sample floor.

    Checkpointed per position: the run costs hours, and a crash or a Ctrl-C two
    hours in must not throw the work away. Re-running resumes from the file.

    Progress is reported against the `n >= 300` floors rather than against the
    row count, so it is visible early whether this month's k-distribution is
    delivering the rarer group at the rate §3b saw — the estimate that sized the
    run assumed it would.
    """
    done: dict[str, dict] = {}
    if checkpoint.exists():
        for line in checkpoint.read_text().splitlines():
            if line.strip():
                row = json.loads(line)
                done[row["fen"]] = row
        print(f"  resuming: {len(done):,} positions already classified", flush=True)

    # No explicit cache key here: StockfishEngine keys its own cache on
    # (fen, engine, params) built from the depth and multipv it is called with,
    # so a search already in data/eval_cache.sqlite is reused automatically.
    started = time.monotonic()
    searched = 0

    with (
        EvalCache() as cache,
        StockfishEngine(command=engine_command, cache=cache) as engine,
        checkpoint.open("a") as sink,
    ):
        for row in moves.iter_rows(named=True):
            fen = row["fen"]
            if fen in done:
                continue

            rows = list(done.values())
            n_narrow = sum(1 for r in rows if r["k"] <= NARROW_MAX_K)
            n_wide = sum(1 for r in rows if r["k"] >= WIDE_MIN_K)
            if n_narrow >= MIN_GROUP_N and n_wide >= MIN_GROUP_N:
                print("  both groups have cleared the sample floor", flush=True)
                break

            board = chess.Board(fen)
            try:
                played = chess.Move.from_uci(row["move_uci"])
            except ValueError:
                continue
            if played not in board.legal_moves:
                continue

            candidates = engine.candidates(
                board, multipv=SEARCH_MULTIPV, depth=SEARCH_DEPTH
            )
            searched += 1

            verdict = classify_position(board, played, candidates)
            if verdict is None:
                continue  # not winning, or genuinely unknown — excluded per §3b
            k, threw = verdict

            record = {"fen": fen, "k": k, "threw": bool(threw)}
            done[fen] = record
            sink.write(json.dumps(record) + "\n")
            sink.flush()

            if searched % 100 == 0:
                elapsed = time.monotonic() - started
                rate = searched / elapsed if elapsed else 0.0
                rows = list(done.values())
                n_narrow = sum(1 for r in rows if r["k"] <= NARROW_MAX_K)
                n_wide = sum(1 for r in rows if r["k"] >= WIDE_MIN_K)
                print(
                    f"  searched {searched:,} ({rate:.2f}/s) — "
                    f"k<=3: {n_narrow}/{MIN_GROUP_N}, k>=12: {n_wide}/{MIN_GROUP_N}",
                    flush=True,
                )

    return list(done.values())


# --------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        required=True,
        help=(
            "Lichess month URL or local .zst path. Must not be the month the fit "
            f"used ({FIT_MONTH})."
        ),
    )
    parser.add_argument(
        "--positions",
        default="data/gate_positions.parquet",
        help="Where the fresh evaluated positions live (built by extract_dataset.py).",
    )
    parser.add_argument(
        "--moves",
        default="data/gate_moves.parquet",
        help="Where the fresh move rows live (built by extract_moves.py).",
    )
    parser.add_argument(
        "--checkpoint",
        default="data/gate_narrowness.jsonl",
        help="Per-position classifications for criterion 3; resumed if present.",
    )
    parser.add_argument("--out", default="data/product_gate.json")
    parser.add_argument("--engine", default="stockfish")
    parser.add_argument(
        "--skip-narrowness",
        action="store_true",
        help="Run criteria 1 and 2 only. Reports as INCOMPLETE, never as a pass.",
    )
    args = parser.parse_args()

    _fresh_month_or_die(args.source)

    positions_path = Path(args.positions)
    moves_path = Path(args.moves)
    if not positions_path.exists():
        print(
            f"missing {positions_path}. Build it first, streaming the fresh month:\n"
            f"  uv run python scripts/extract_dataset.py --source {args.source} "
            f"--out {positions_path}",
            file=sys.stderr,
        )
        return 2

    print("Pre-registered product gate (plan 013 §7)")
    print(f"source: {args.source}\n")

    frame = pl.read_parquet(positions_path)
    actual = frame["result"].to_numpy().astype(np.float64)

    fitted_model = FittedWinProb.load()
    lichess_model = LichessFormula()

    print(f"scoring {frame.height:,} fresh positions ...", flush=True)
    fitted = _predict_all(fitted_model, frame)
    lichess = _predict_all(lichess_model, frame)

    criteria = [
        check_calibration(fitted, actual),
        check_disagreement(fitted, lichess, actual),
    ]

    if args.skip_narrowness:
        print("\nskipping criterion 3 (--skip-narrowness)\n")
    elif not moves_path.exists():
        print(
            f"missing {moves_path}. Build it first, streaming the fresh month:\n"
            f"  uv run python scripts/extract_moves.py --source {args.source} "
            f"--out {moves_path}",
            file=sys.stderr,
        )
        return 2
    else:
        print("\ncriterion 3: searching fresh winning positions ...", flush=True)
        rows = gather_narrowness(
            pl.read_parquet(moves_path),
            Path(args.checkpoint),
            engine_command=args.engine,
        )
        criteria.append(check_narrowness(rows))

    print("\n" + "=" * 72)
    print("PRE-REGISTERED PRODUCT GATE — plan 013 §7")
    print("=" * 72)
    for criterion in criteria:
        print(criterion.render())

    complete = len(criteria) == 3
    passed = all(c.passed for c in criteria)

    print("-" * 72)
    if not complete:
        verdict = "INCOMPLETE — criterion 3 not run; this is not a pass"
    elif passed:
        verdict = "PASS — the accuracy claims may be made publicly"
    else:
        verdict = "FAIL — fix or narrow the claim, re-run on another fresh month"
    print(verdict)
    if complete and not passed:
        print("The claim that failed does not ship (plan 013 §7.4).")
    print("=" * 72)

    Path(args.out).write_text(
        json.dumps(
            {
                "source": args.source,
                # Recorded so a result can always be traced to the data that
                # produced it. A run against the fitting corpus is a smoke test,
                # not a gate result, and the file has to say which it was.
                "positions_path": str(positions_path),
                "moves_path": None if args.skip_narrowness else str(moves_path),
                "complete": complete,
                "passed": passed and complete,
                "criteria": [
                    {
                        "number": c.number,
                        "name": c.name,
                        "passed": c.passed,
                        **c.stats,
                    }
                    for c in criteria
                ],
            },
            indent=2,
        )
        + "\n"
    )
    print(f"\nwrote {args.out}")

    return 0 if (complete and passed) else 1


if __name__ == "__main__":
    raise SystemExit(main())
