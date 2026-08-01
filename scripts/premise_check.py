"""Plan 001 Phase 2 — the premise check.

Streams a Lichess dump, buckets annotated positions by eval x rating x clock, and
compares the observed human score rate against the Lichess formula.

The pre-registered pass condition, from `docs/plans/001-win-probability-curve.md`:

    At eval <= -4, in the <1600 rating band at blitz clocks, the observed human
    score rate is >= 5%, where Stockfish's self-play curve gives ~0%.

    >= 5%  -> premise holds, continue to Phase 3
    2-5%   -> weak but real; revise delta expectations downward
    < 2%   -> premise fails; stop and reconsider

The threshold was written down before any data was looked at. It is not adjusted
here, and it should not be adjusted after seeing the output.

Stockfish's WDL curve is not overlaid numerically because the engine is not a
dependency until Phase 4. The plan's own characterisation of it (~0% at eval <= -4)
is what the condition is stated against, so the comparison it calls for is intact.

Usage:
    uv run python scripts/premise_check.py --limit-positions 300000
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from swindlefish.data.extract import extract_positions, parse_headers
from swindlefish.data.schema import PositionRecord
from swindlefish.data.stream import iter_games
from swindlefish.winprob.baselines import LichessFormula

DEFAULT_SOURCE = "https://database.lichess.org/standard/lichess_db_standard_rated_2025-01.pgn.zst"

# 1-pawn buckets from -8 to +8, per the plan.
EVAL_BUCKETS = list(range(-8, 9))

RATING_BANDS: list[tuple[str, int, int]] = [
    ("<1200", 0, 1200),
    ("1200-1600", 1200, 1600),
    ("1600-2000", 1600, 2000),
    ("2000+", 2000, 10_000),
]

CLOCK_BANDS: list[tuple[str, float, float]] = [
    ("<10s", 0.0, 10.0),
    ("10-30s", 10.0, 30.0),
    ("30s-2m", 30.0, 120.0),
    (">2m", 120.0, math.inf),
]


@dataclass
class Bucket:
    """Running tally for one eval x rating x clock cell."""

    total: float = 0.0
    count: int = 0

    def add(self, result: float) -> None:
        self.total += result
        self.count += 1

    @property
    def score_rate(self) -> float | None:
        return self.total / self.count if self.count else None


def eval_bucket(record: PositionRecord) -> int:
    """Pawn-valued bucket index, clamped to [-8, +8]."""
    pawns = record.eval_scalar / 100.0
    return max(-8, min(8, math.floor(pawns + 0.5)))


def band_of(value: float, bands: list[tuple[str, float, float]]) -> str | None:
    for name, low, high in bands:
        if low <= value < high:
            return name
    return None


def rating_band(rating: int) -> str | None:
    for name, low, high in RATING_BANDS:
        if low <= rating < high:
            return name
    return None


def is_blitz(time_control: str) -> bool:
    """Blitz by the Lichess definition: 180s <= estimated duration < 480s.

    Lichess classifies on base + 40*increment, so 3+0 and 3+2 are both blitz.
    """
    if "+" not in time_control:
        return False
    base, _, increment = time_control.partition("+")
    try:
        estimated = float(base) + 40.0 * float(increment)
    except ValueError:
        return False
    return 180.0 <= estimated < 480.0


def collect(source: str, limit_positions: int, max_games: int | None) -> dict:
    """Stream until `limit_positions` qualifying records have been binned."""
    buckets: dict[tuple[int, str, str], Bucket] = defaultdict(Bucket)
    # The gate cell: eval <= -4, rating <1600, blitz. Tallied separately so the
    # decision does not depend on how the plotting buckets happen to be sliced.
    gate = Bucket()
    gate_by_eval: dict[int, Bucket] = defaultdict(Bucket)
    # Splitting the gate cell by termination separates "held on and won" from
    # "opponent flagged". Both are real ways a lost position gets saved and both
    # belong in the score rate, but the mix is the single most decision-relevant
    # secondary observation: it says how much of the effect is clock-driven.
    gate_by_termination: dict[str, Bucket] = defaultdict(Bucket)
    gate_mate = Bucket()
    gate_cp = Bucket()

    positions = 0
    games_seen = 0
    games_used = 0

    for game_text in iter_games(source, limit=max_games):
        games_seen += 1
        records = extract_positions(game_text)
        if records:
            games_used += 1
        termination = parse_headers(game_text).get("Termination", "?") if records else "?"

        for record in records:
            rband = rating_band(record.stm_rating)
            cband = band_of(record.stm_clock, CLOCK_BANDS)
            if rband is None or cband is None:
                continue

            ebucket = eval_bucket(record)
            buckets[(ebucket, rband, cband)].add(record.result)
            positions += 1

            # Gate condition. Mate-for-the-opponent counts as eval <= -4.
            pawns = record.eval_scalar / 100.0
            if pawns <= -4.0 and record.stm_rating < 1600 and is_blitz(record.time_control):
                gate.add(record.result)
                gate_by_eval[eval_bucket(record)].add(record.result)
                gate_by_termination[termination].add(record.result)
                (gate_mate if record.mate_in is not None else gate_cp).add(record.result)

        if positions >= limit_positions:
            break

        if games_seen % 20000 == 0:
            print(
                f"  {games_seen:,} games -> {positions:,} positions "
                f"(gate cell n={gate.count:,})",
                file=sys.stderr,
            )

    return {
        "buckets": buckets,
        "gate": gate,
        "gate_by_eval": gate_by_eval,
        "gate_by_termination": gate_by_termination,
        "gate_mate": gate_mate,
        "gate_cp": gate_cp,
        "positions": positions,
        "games_seen": games_seen,
        "games_used": games_used,
    }


def verdict_for(score_rate: float) -> tuple[str, str]:
    """Map the observed gate score rate onto the pre-registered outcomes."""
    percent = 100 * score_rate
    if percent >= 5.0:
        return "PASS", "Premise holds. Continue to Phase 3."
    if percent >= 2.0:
        return "WEAK", "Weak but real. Continue, but revise delta expectations downward."
    return "FAIL", "Premise fails. Stop and reconsider."


def report(stats: dict) -> dict:
    """Print the comparison table and the go/no-go verdict."""
    lichess = LichessFormula()
    buckets: dict[tuple[int, str, str], Bucket] = stats["buckets"]

    print()
    print("=" * 78)
    print("PREMISE CHECK — human score rate vs the Lichess formula")
    print("=" * 78)
    print(
        f"games streamed: {stats['games_seen']:,}   "
        f"annotated: {stats['games_used']:,}   "
        f"positions: {stats['positions']:,}"
    )

    for rband, _, _ in [(b[0], b[1], b[2]) for b in RATING_BANDS]:
        print(f"\n--- rating {rband} " + "-" * (62 - len(rband)))
        header = f"{'eval':>6} | {'lichess':>8} |"
        for cname, _, _ in CLOCK_BANDS:
            header += f" {cname:>14} |"
        print(header)
        print("-" * len(header))

        for ebucket in EVAL_BUCKETS:
            baseline = lichess.predict(eval_cp=ebucket * 100)
            row = f"{ebucket:>+6} | {baseline:>7.1%} |"
            for cname, _, _ in CLOCK_BANDS:
                bucket = buckets.get((ebucket, rband, cname))
                if bucket is None or bucket.count < 30:
                    row += f" {'-':>14} |"
                else:
                    cell = f"{bucket.score_rate:.1%} (n={bucket.count:,})"
                    row += f" {cell:>14} |"
            print(row)

    gate: Bucket = stats["gate"]
    print()
    print("=" * 78)
    print("PRE-REGISTERED PASS CONDITION")
    print("=" * 78)
    print("  eval <= -4, rating <1600, blitz")
    print("  Stockfish self-play curve at this eval: ~0%")
    print(f"  Lichess formula at -4.0:                {lichess.predict(eval_cp=-400):.2%}")
    print()

    if gate.count == 0:
        print("  INSUFFICIENT DATA — no positions matched the gate cell.")
        return {"verdict": "INSUFFICIENT", "gate_n": 0}

    score_rate = gate.score_rate
    assert score_rate is not None
    verdict, message = verdict_for(score_rate)

    print(f"  observed human score rate:              {score_rate:.2%}")
    print(f"  n = {gate.count:,}")
    print()
    print(f"  VERDICT: {verdict} — {message}")

    gate_by_eval: dict[int, Bucket] = stats["gate_by_eval"]
    print("\n  breakdown by eval bucket:")
    for ebucket in sorted(gate_by_eval):
        bucket = gate_by_eval[ebucket]
        if bucket.count >= 30:
            print(f"    {ebucket:>+3}: {bucket.score_rate:>7.2%}  (n={bucket.count:,})")

    # Where the saves come from. A high time-forfeit share is the clock effect the
    # project is built on; a high "Normal" rate would mean players are genuinely
    # defending lost positions. The two have different consequences for scoring.
    gate_by_termination: dict[str, Bucket] = stats["gate_by_termination"]
    print("\n  breakdown by termination:")
    for name, bucket in sorted(
        gate_by_termination.items(), key=lambda kv: -kv[1].count
    ):
        if bucket.count >= 30:
            share = bucket.count / gate.count
            print(
                f"    {name:<16} {bucket.score_rate:>7.2%}  "
                f"(n={bucket.count:,}, {share:.0%} of cell)"
            )

    gate_mate: Bucket = stats["gate_mate"]
    gate_cp: Bucket = stats["gate_cp"]
    print("\n  mate scores vs centipawn evals:")
    for label, bucket in (("forced mate", gate_mate), ("centipawn", gate_cp)):
        if bucket.count >= 30:
            print(f"    {label:<16} {bucket.score_rate:>7.2%}  (n={bucket.count:,})")

    termination_summary = {
        name: {"score_rate": b.score_rate, "n": b.count}
        for name, b in gate_by_termination.items()
        if b.count >= 30
    }

    return {
        "verdict": verdict,
        "message": message,
        "gate_score_rate": score_rate,
        "gate_n": gate.count,
        "gate_by_termination": termination_summary,
        "gate_score_rate_excluding_mate": gate_cp.score_rate,
        "positions": stats["positions"],
        "games_seen": stats["games_seen"],
        "games_used": stats["games_used"],
    }


def write_plot(stats: dict, path: Path) -> bool:
    """Write the curve comparison plot. Returns False if matplotlib is absent."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    buckets: dict[tuple[int, str, str], Bucket] = stats["buckets"]
    lichess = LichessFormula()

    fig, axes = plt.subplots(2, 2, figsize=(13, 9), sharex=True, sharey=True)
    evals = EVAL_BUCKETS

    for ax, (rband, _, _) in zip(axes.flat, RATING_BANDS, strict=False):
        ax.plot(
            evals,
            [lichess.predict(eval_cp=e * 100) for e in evals],
            "k--",
            linewidth=2,
            label="Lichess formula",
            zorder=10,
        )
        # Stockfish self-play is ~0 below -4 and ~1 above +4: the step-like shape
        # the flatness of the human curve is being measured against.
        ax.plot(
            evals,
            [1.0 / (1.0 + math.exp(-1.2 * e)) for e in evals],
            ":",
            color="crimson",
            linewidth=2,
            label="engine-like (steep)",
            zorder=9,
        )

        for cname, _, _ in CLOCK_BANDS:
            xs, ys = [], []
            for e in evals:
                bucket = buckets.get((e, rband, cname))
                if bucket is not None and bucket.count >= 30:
                    xs.append(e)
                    ys.append(bucket.score_rate)
            if xs:
                ax.plot(xs, ys, "o-", markersize=4, linewidth=1.5, label=f"clock {cname}")

        ax.set_title(f"rating {rband}")
        ax.grid(alpha=0.3)
        ax.axhline(0.5, color="grey", linewidth=0.5)
        ax.axvline(0, color="grey", linewidth=0.5)
        ax.set_ylim(0, 1)

    for ax in axes[1]:
        ax.set_xlabel("evaluation (pawns, side-to-move POV)")
    for ax in axes[:, 0]:
        ax.set_ylabel("score rate (win + ½·draw)")
    axes[0][0].legend(fontsize=8, loc="upper left")

    fig.suptitle(
        "Human win-probability curves by rating and clock (Plan 001 Phase 2)",
        fontsize=13,
    )
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=140)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=DEFAULT_SOURCE, help="URL or local .zst path")
    parser.add_argument("--limit-positions", type=int, default=300_000)
    parser.add_argument("--max-games", type=int, default=None)
    parser.add_argument("--plot", default="data/premise_check.png")
    parser.add_argument("--json-out", default="data/premise_check.json")
    args = parser.parse_args()

    print(f"streaming from {args.source}", file=sys.stderr)
    stats = collect(args.source, args.limit_positions, args.max_games)
    summary = report(stats)

    plot_path = Path(args.plot)
    if write_plot(stats, plot_path):
        print(f"\n  plot written to {plot_path}")
    else:
        print("\n  matplotlib not installed — plot skipped (uv sync --extra plot)")

    json_path = Path(args.json_out)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(summary, indent=2))
    print(f"  summary written to {json_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
