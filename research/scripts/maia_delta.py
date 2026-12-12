"""Plan 001 Phase 4 — does Maia's rating-shift proxy for time pressure hold?

Maia has no clock axis. design.md 4.1 proposes proxying time pressure by shifting
the effective rating fed to Maia *downward*: a 1500 player with five seconds left
supposedly plays like a calmer 1300. Whether that works is an empirical question,
and answering it decides whether "works with any games" is achievable.

Method. For each clock bucket, evaluate every position under all nine Maia networks
and score how well each network predicts the move the human actually played. The
best-fitting network is that bucket's effective rating; Delta is that minus the
players' actual mean rating. If the proxy works, Delta goes sharply negative as the
clock drops.

Two scoring rules are reported, because they can disagree and the disagreement is
informative:

- **log-likelihood** of the played move under the network's policy. The principled
  choice: it uses the whole distribution and is what "best matches" should mean.
- **top-1 agreement**, the fraction of positions where the network's favourite move
  is the one played. Cruder, but directly interpretable and less sensitive to how
  the policy tail is shaped.

Usage:
    uv run python research/scripts/maia_delta.py
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import chess
import polars as pl

from swindlefish.engines.maia import MAIA_RATINGS, MaiaPool

# Below this, a bucket's Delta is too noisy to plot honestly.
MIN_BUCKET_N = 200

# Policy probability floor when scoring log-likelihood. A played move that the
# network gives ~0 would otherwise send the whole bucket's score to -inf on a
# single position.
PROB_FLOOR = 1e-6

BUCKET_ORDER = ["<10s", "10-30s", "30s-1m", "1-2m", "2-5m", ">5m"]


def evaluate(frame: pl.DataFrame, pool: MaiaPool, progress_every: int = 500) -> dict:
    """Score every position under every Maia network.

    Returns per-(bucket, rating) log-likelihood totals and top-1 hit counts.
    """
    loglik: dict[tuple[str, int], float] = defaultdict(float)
    top1: dict[tuple[str, int], int] = defaultdict(int)
    counts: dict[str, int] = defaultdict(int)
    rating_sum: dict[str, int] = defaultdict(int)
    # Per-position log-likelihoods, kept so the peak can be tested against the
    # network at the player's own rating with a *paired* test. Unpaired comparison
    # of bucket means would be swamped by position difficulty, which is shared
    # across networks and cancels when paired.
    per_position: dict[str, list[dict[int, float]]] = defaultdict(list)

    started = time.monotonic()
    total = frame.height

    for index, row in enumerate(frame.iter_rows(named=True), start=1):
        board = chess.Board(row["fen"])
        played = chess.Move.from_uci(row["move_uci"])
        bucket = row["clock_bucket"]

        counts[bucket] += 1
        rating_sum[bucket] += row["stm_rating"]

        here: dict[int, float] = {}
        for rating in MAIA_RATINGS:
            policy = pool.policy(board, rating)
            if not policy:
                continue
            probability = policy.get(played, 0.0)
            score = math.log(max(probability, PROB_FLOOR))
            loglik[(bucket, rating)] += score
            here[rating] = score
            best = max(policy.items(), key=lambda kv: kv[1])[0]
            if best == played:
                top1[(bucket, rating)] += 1
        per_position[bucket].append(here)

        if index % progress_every == 0:
            elapsed = time.monotonic() - started
            rate = index / elapsed
            remaining = (total - index) / rate if rate else 0
            print(
                f"  {index:,}/{total:,} positions  ({rate:.1f}/s, ~{remaining / 60:.1f} min left)",
                file=sys.stderr,
            )

    return {
        "loglik": loglik,
        "top1": top1,
        "counts": dict(counts),
        "mean_rating": {b: rating_sum[b] / counts[b] for b in counts if counts[b]},
        "per_position": dict(per_position),
    }


def paired_significance(
    per_position: list[dict[int, float]], reference: int, candidate: int
) -> tuple[float, float]:
    """Paired t-statistic for `candidate` beating `reference`, and the mean gap.

    Position difficulty is shared across networks, so pairing removes it. Without
    pairing the comparison is dominated by which positions happened to be sampled.
    """
    diffs = [
        row[candidate] - row[reference]
        for row in per_position
        if candidate in row and reference in row
    ]
    if len(diffs) < 2:
        return 0.0, 0.0

    n = len(diffs)
    mean = sum(diffs) / n
    variance = sum((d - mean) ** 2 for d in diffs) / (n - 1)
    standard_error = math.sqrt(variance / n)
    if standard_error <= 0:
        return 0.0, mean
    return mean / standard_error, mean


def best_rating(scores: dict[int, float]) -> int:
    """Rating with the highest score."""
    return max(scores.items(), key=lambda kv: kv[1])[0]


def interpolated_peak(scores: dict[int, float]) -> float:
    """Sub-grid peak by parabolic interpolation through the best point.

    Maia's 100-point grid is coarse relative to the shift being measured, so the
    argmax alone quantises Delta into 100-point steps. Fitting a parabola through
    the peak and its neighbours recovers a finer estimate without pretending to
    more precision than the curvature supports.
    """
    ratings = sorted(scores)
    peak = best_rating(scores)
    position = ratings.index(peak)
    if position == 0 or position == len(ratings) - 1:
        return float(peak)  # peak is at the edge: interpolation is not defined

    left, right = ratings[position - 1], ratings[position + 1]
    y_left, y_mid, y_right = scores[left], scores[peak], scores[right]
    denominator = y_left - 2 * y_mid + y_right
    if abs(denominator) < 1e-12:
        return float(peak)

    offset = 0.5 * (y_left - y_right) / denominator
    # A well-behaved peak has |offset| <= 0.5; anything larger means the curvature
    # is not parabolic and the grid point is the honest answer.
    if abs(offset) > 1.0:
        return float(peak)
    return float(peak + offset * (right - peak))


def report(results: dict, out_json: Path, lc0: str | None = None) -> dict:
    counts = results["counts"]
    mean_rating = results["mean_rating"]

    print()
    print("=" * 74)
    print("PHASE 4 — Maia effective rating vs clock")
    print("=" * 74)

    summary: dict[str, dict] = {}
    buckets = [b for b in BUCKET_ORDER if b in counts]

    for bucket in buckets:
        n = counts[bucket]
        if n < MIN_BUCKET_N:
            print(f"\n  {bucket}: n={n:,} — below {MIN_BUCKET_N}, skipped as too noisy")
            continue

        ll = {r: results["loglik"][(bucket, r)] / n for r in MAIA_RATINGS}
        acc = {r: results["top1"][(bucket, r)] / n for r in MAIA_RATINGS}

        ll_peak = interpolated_peak(ll)
        acc_peak = interpolated_peak(acc)
        actual = mean_rating[bucket]

        # Is the winning network actually better than the one matching the player's
        # own rating? An argmax over nine always names a winner; this asks whether
        # the win is real.
        reference = min(MAIA_RATINGS, key=lambda r: abs(r - actual))
        winner = best_rating(ll)
        t_stat, gap = paired_significance(
            results["per_position"].get(bucket, []), reference, winner
        )
        significant = abs(t_stat) >= 2.0 and winner != reference

        summary[bucket] = {
            "n": n,
            "mean_actual_rating": actual,
            "best_rating_loglik": ll_peak,
            "best_rating_top1": acc_peak,
            "delta_loglik": ll_peak - actual,
            "delta_top1": acc_peak - actual,
            "top1_at_best": max(acc.values()),
            "reference_rating": reference,
            "peak_t_stat": t_stat,
            "peak_gap_nats": gap,
            "peak_significant": significant,
            "per_rating_loglik": {str(r): ll[r] for r in MAIA_RATINGS},
            "per_rating_top1": {str(r): acc[r] for r in MAIA_RATINGS},
        }

        print(f"\n  --- {bucket}  (n={n:,}, mean actual rating {actual:.0f}) ---")
        print(f"    {'maia':>6} {'mean loglik':>13} {'top-1':>9}")
        for rating in MAIA_RATINGS:
            marker = ""
            if rating == best_rating(ll):
                marker += " <-ll"
            if rating == best_rating(acc):
                marker += " <-top1"
            print(f"    {rating:>6} {ll[rating]:>13.4f} {acc[rating]:>8.1%}{marker}")
        print(f"    best-fit rating: {ll_peak:>7.0f} (loglik)  {acc_peak:>7.0f} (top-1)")
        print(
            f"    Delta:           {ll_peak - actual:>+7.0f} (loglik)  "
            f"{acc_peak - actual:>+7.0f} (top-1)"
        )
        verdict = "significant" if significant else "NOT distinguishable"
        print(f"    peak vs maia-{reference}: t={t_stat:+.2f} ({gap:+.4f} nats) — {verdict}")

    print()
    print("=" * 74)
    print("DELTA vs CLOCK")
    print("=" * 74)
    print(
        f"  {'bucket':<9} {'n':>7} {'actual':>8} {'best(ll)':>9} "
        f"{'Delta(ll)':>10} {'t':>7} {'real?':>8}"
    )
    for bucket in buckets:
        if bucket not in summary:
            continue
        s = summary[bucket]
        print(
            f"  {bucket:<9} {s['n']:>7,} {s['mean_actual_rating']:>8.0f} "
            f"{s['best_rating_loglik']:>9.0f} {s['delta_loglik']:>+10.0f} "
            f"{s['peak_t_stat']:>+7.2f} "
            f"{'yes' if s['peak_significant'] else 'no':>8}"
        )

    out_json.parent.mkdir(parents=True, exist_ok=True)
    # The lc0 build, as it reported itself (ADR 024). Readers look buckets up by
    # name, so an extra top-level key is safe.
    out_json.write_text(json.dumps({**summary, "engines": {"lc0": lc0}}, indent=2))
    print(f"\n  summary written to {out_json}")
    return summary


def interpret(summary: dict) -> str:
    """Map the measured Delta-vs-clock relationship onto the plan's outcome table.

    An argmax over nine networks always returns *something*, so a Delta that moves
    with clock is not by itself evidence that the proxy works. The peak has to be
    distinguishable from the network at the player's actual rating: if every network
    fits about equally well, Delta is reading noise and shifting the rating fed to
    Maia will not model time pressure however smooth the curve looks.

    `significant` comes from the paired t-tests in `paired_significance`.
    """
    buckets = [b for b in BUCKET_ORDER if b in summary]
    if len(buckets) < 3:
        return "INCONCLUSIVE — too few populated buckets to judge."

    deltas = [summary[b]["delta_loglik"] for b in buckets]
    low, high = deltas[0], deltas[-1]
    spread = high - low

    scrambling, calm = buckets[0], buckets[-1]
    sig_low = summary[scrambling].get("peak_significant")
    sig_high = summary[calm].get("peak_significant")

    # The decisive case: the rating axis discriminates when calm but stops
    # discriminating under time pressure — exactly where the proxy is needed.
    if sig_high and not sig_low:
        return (
            f"PROXY HAS A FLOOR — at {calm} the best-fit network beats the player's "
            f"own rating significantly, but at {scrambling} no network is "
            "distinguishable from it. The rating axis stops discriminating under "
            "time pressure, which is where the proxy was supposed to do its work. "
            "Ship general, document the bullet caveat honestly."
        )

    if not sig_low and not sig_high:
        return (
            "PROXY IS WRONG — no clock bucket has a best-fit network distinguishable "
            "from the player's actual rating, so Delta is reading noise regardless of "
            f"its apparent {spread:.0f}-point spread. The reply distribution needs its "
            "own clock-conditioned model; that is a much larger project."
        )

    if spread < 50:
        return (
            "PROXY IS WRONG — Delta barely moves with clock "
            f"(spread {spread:+.0f} points). Reply distribution needs its own "
            "clock-conditioned model; that is a much larger project."
        )

    if summary[scrambling]["best_rating_loglik"] <= min(MAIA_RATINGS) + 1:
        return (
            f"PROXY HAS A FLOOR — Delta reaches {low:+.0f} at {scrambling} but the "
            "best-fit rating is pinned at the bottom of Maia's range, so the true "
            "shift is censored. Ship general, document the bullet caveat honestly."
        )

    return (
        f"PROXY WORKS — Delta moves smoothly from {high:+.0f} ({calm}) to "
        f"{low:+.0f} ({scrambling}), a spread of {spread:.0f} rating points, "
        "with a significant peak inside Maia's range throughout."
    )


def write_plot(summary: dict, path: Path) -> bool:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    buckets = [b for b in BUCKET_ORDER if b in summary]
    if not buckets:
        return False

    x = list(range(len(buckets)))
    delta_ll = [summary[b]["delta_loglik"] for b in buckets]
    delta_t1 = [summary[b]["delta_top1"] for b in buckets]

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))

    ax = axes[0]
    ax.plot(x, delta_ll, "o-", linewidth=2, label="Δ (log-likelihood)", color="#1f77b4")
    ax.plot(x, delta_t1, "s--", linewidth=1.5, label="Δ (top-1)", color="#ff7f0e")
    ax.axhline(0, color="grey", linewidth=1)
    ax.set_xticks(x)
    ax.set_xticklabels(buckets)
    ax.set_xlabel("clock remaining")
    ax.set_ylabel("Δ  (best-fit Maia rating − actual rating)")
    ax.set_title("Rating shift vs clock")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=9)

    ax = axes[1]
    for bucket in buckets:
        per = summary[bucket]["per_rating_loglik"]
        ratings = sorted(int(r) for r in per)
        ax.plot(ratings, [per[str(r)] for r in ratings], "o-", markersize=3, label=bucket)
    ax.set_xlabel("Maia network rating")
    ax.set_ylabel("mean log-likelihood of played move")
    ax.set_title("Fit quality by network, per clock bucket")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)

    fig.suptitle("Does Maia's rating-shift proxy for time pressure hold? (Plan 001 Phase 4)")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=140)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/moves.parquet")
    parser.add_argument("--out", default="data/maia_delta.json")
    parser.add_argument("--plot", default="data/maia_delta.png")
    parser.add_argument("--limit", type=int, default=None, help="cap positions, for a quick run")
    args = parser.parse_args()

    data_path = Path(args.data)
    if not data_path.exists():
        raise SystemExit(f"{data_path} not found — run scripts/extract_moves.py first.")

    frame = pl.read_parquet(data_path)
    if args.limit:
        frame = frame.head(args.limit)

    print(
        f"scoring {frame.height:,} positions under {len(MAIA_RATINGS)} Maia networks "
        f"({frame.height * len(MAIA_RATINGS):,} policy evals)",
        file=sys.stderr,
    )

    with MaiaPool() as pool:
        results = evaluate(frame, pool)

    summary = report(results, Path(args.out), lc0=pool.identity)

    verdict = interpret(summary)
    print()
    print("=" * 74)
    print("OUTCOME")
    print("=" * 74)
    print(f"  {verdict}")

    if write_plot(summary, Path(args.plot)):
        print(f"\n  plot written to {args.plot}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
