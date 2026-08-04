"""Plan 008 — do two-move traps exist, and are they outside Stockfish's top five?

ADR 010 closed the move-level objective *at depth 1 over top-5 candidates*. Both
halves of that scope were untested assumptions:

**Depth 1 cannot represent a two-move trap.** The scorer evaluates the position
immediately after the opponent's reply, but a swindle is usually "I play this, they
take, *then* the tactic appears". One ply beyond the horizon, that move is
indistinguishable from a blunder.

**Candidate width was never widened.** Reply width went to 20 (ADR 004); our own
candidate set stayed at Stockfish's top five.

`candidate_coverage.json` appears to settle the second question — 80.5% of played
escape moves are already top-5 — but it cannot. Coverage measures moves humans
*played and won with*, so it is blind to traps nobody found. Correcting that needs an
engine search rather than a harvest of game results, which is what this does.

A candidate is a trap when it looks like a blunder at depth 1 but wins material or
better at depth 2 against the opponent's *natural* reply. Self-model is Stockfish's
best move: the tool exists to tell the user the trap is there, so assuming they play
the refutation once shown is the right model.

This uses Stockfish alone — no win-probability curve, no opponent temperature, no
expected-score sum. If those components are wrong, this probe is unaffected.

Usage:
    uv run python scripts/trap_probe.py --limit 200
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

import chess
import polars as pl

from swindlefish.cache import EvalCache
from swindlefish.engines.stockfish import DEFAULT_DEPTH, StockfishEngine

sys.path.insert(0, str(Path(__file__).parent))
from validate_scoring import limit_per_group, select  # noqa: E402

# Pre-registered in docs/plans/008-depth-two-trap-probe.md before measurement.
# How much worse than the best candidate a move must look, for a depth-1 scorer to
# reject it as a blunder.
APPARENT_BLUNDER_CP = 100
# How much better than the starting evaluation the position must be after the trap
# springs, for the sacrifice to have been worth it.
TRAP_PAYOFF_CP = 100
# Prevalence below which two-move traps count as too rare to justify depth 2.
PREVALENCE_FLOOR = 0.10
# Fraction of traps that must sit outside the top five for candidate width to be
# judged a binding constraint alongside depth.
OUTSIDE_TOP5_FRACTION = 1 / 3

PROBE_MULTIPV = 20

# A position with this few legal moves offers no real choice, so "does a trap exist
# here?" is not a meaningful question — there is nothing to choose between. These are
# common in the severity-matched samples (27% of primary, 57% of the clock-matched
# scramble sample sit at four or fewer), and counting them in the denominator would
# dilute prevalence with positions that never had a decision to make. Prevalence is
# reported both ways so the choice of denominator is visible rather than assumed.
MIN_LEGAL_MOVES = 5


PIECE_VALUE = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
}


def _natural_reply(board: chess.Board, engine: StockfishEngine, depth: int) -> chess.Move | None:
    """The move a club player reaches for: the biggest capture on offer.

    Not the engine's best. A trap is a move whose *natural* reply loses, so modelling
    the reply as optimal makes traps undetectable by construction. Material is what
    club players grab, and "they take, then the tactic appears" is the shape of a
    swindle, so the highest-value capture stands in for the natural move. With
    nothing to capture there is no bait, and the engine's best reply is used instead.
    """
    best_capture = None
    best_value = 0
    for candidate in board.legal_moves:
        captured = board.piece_at(candidate.to_square)
        if captured is None:
            continue
        value = PIECE_VALUE.get(captured.piece_type, 0)
        if value > best_value:
            best_value = value
            best_capture = candidate
    if best_capture is not None:
        return best_capture
    replies = engine.candidates(board, multipv=1, depth=depth)
    return replies[0][0] if replies else None


def find_traps(
    board: chess.Board,
    engine: StockfishEngine,
    depth: int,
    multipv: int,
) -> tuple[list[dict], int]:
    """Return traps in this position and the number of candidates examined.

    A trap looks like a blunder now and pays off after the opponent's natural reply.
    """
    candidates = engine.candidates(board, multipv=multipv, depth=depth)
    if len(candidates) < 2:
        return [], len(candidates)

    best_eval = candidates[0][1].scalar
    traps: list[dict] = []

    for rank, (move, score) in enumerate(candidates, start=1):
        apparent = score.scalar
        # (1) Does it look like a blunder? The top candidate never does.
        if best_eval - apparent < APPARENT_BLUNDER_CP:
            continue

        after = board.copy(stack=False)
        after.push(move)
        if after.is_game_over():
            continue

        # (2) The opponent's *natural* reply — not their best.
        #
        # An earlier version of this probe used Stockfish's top reply here, on the
        # reasoning that a trap surviving a perfect opponent is the strict test. That
        # was wrong in the same way ADR 004's reply support was wrong: a perfect
        # opponent never falls for a trap, so the payoff condition was unreachable by
        # construction. Measured over 364 apparent-blunder candidates, the best
        # payoff was +44cp and the median -285cp — no trap could ever have been
        # found, whatever the position.
        #
        # A trap is defined by the *natural* move losing. The most forcing-looking
        # human reply is the capture: material is the thing club players reach for,
        # and "they take, then the tactic appears" is the shape of a real swindle. So
        # the reply modelled here is the highest-value capture available, falling
        # back to the engine's best when nothing can be taken.
        reply = _natural_reply(after, engine, depth)
        if reply is None:
            continue

        sprung = after.copy(stack=False)
        sprung.push(reply)
        if sprung.is_game_over():
            outcome = sprung.outcome()
            if outcome is not None and outcome.winner == board.turn:
                traps.append(
                    {
                        "rank": rank,
                        "move": move.uci(),
                        "apparent_cp": apparent,
                        "payoff_cp": None,
                        "mate": True,
                    }
                )
            continue

        # (3) Our evaluation after the trap springs, from our point of view.
        resulting = engine.evaluate(sprung, depth=depth).scalar
        if resulting - best_eval >= TRAP_PAYOFF_CP:
            traps.append(
                {
                    "rank": rank,
                    "move": move.uci(),
                    "apparent_cp": apparent,
                    "payoff_cp": resulting,
                    "mate": False,
                }
            )

    return traps, len(candidates)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/swindles.parquet")
    parser.add_argument("--regime", choices=("primary", "secondary"), default="primary")
    parser.add_argument("--limit", type=int, default=100, help="positions per group")
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--multipv", type=int, default=PROBE_MULTIPV)
    parser.add_argument("--out", default="data/trap_probe.json")
    args = parser.parse_args()

    path = Path(args.data)
    if not path.exists():
        raise SystemExit(f"{path} not found — run scripts/sample_swindles.py first")

    frame = limit_per_group(select(pl.read_parquet(path), args.regime), args.limit)
    if frame.height == 0:
        raise SystemExit(f"no positions match the {args.regime} regime")

    print(
        f"{args.regime}: {frame.height} positions, top-{args.multipv} candidates, "
        f"depth {args.depth}",
        file=sys.stderr,
    )
    print(
        f"trap = looks >={APPARENT_BLUNDER_CP}cp worse now, "
        f">={TRAP_PAYOFF_CP}cp better after the natural reply",
        file=sys.stderr,
    )

    with_trap = 0
    with_trap_choiceful = 0
    scanned = 0
    choiceful = 0
    all_traps: list[dict] = []
    ranks: Counter[int] = Counter()
    candidates_seen: list[int] = []
    started = time.monotonic()

    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        for index, row in enumerate(frame.iter_rows(named=True), start=1):
            board = chess.Board(row["fen"])
            has_choice = board.legal_moves.count() >= MIN_LEGAL_MOVES
            traps, n_candidates = find_traps(board, engine, args.depth, args.multipv)
            scanned += 1
            if has_choice:
                choiceful += 1
                if traps:
                    with_trap_choiceful += 1
            candidates_seen.append(n_candidates)
            if traps:
                with_trap += 1
                for trap in traps:
                    trap["group"] = row["group"]
                    # Carry the position so downstream work can score exactly the
                    # positions a trap was found in. Plan 007 Phase 2 needs these:
                    # depth-2 scoring has to be checked on positions known to contain
                    # the phenomenon before it is checked on a random sample.
                    trap["fen"] = row["fen"]
                    trap["legal_moves"] = board.legal_moves.count()
                    ranks[trap["rank"]] += 1
                all_traps.extend(traps)

            if index % 20 == 0:
                rate = index / (time.monotonic() - started)
                remaining = (frame.height - index) / rate if rate else 0.0
                print(
                    f"  {index}/{frame.height} ({rate:.2f}/s, "
                    f"~{remaining / 60:.0f} min left) traps in {with_trap}",
                    file=sys.stderr,
                )

    prevalence_all = with_trap / scanned if scanned else 0.0
    # The headline denominator: positions that actually offered a choice.
    prevalence = with_trap_choiceful / choiceful if choiceful else 0.0
    outside_top5 = sum(count for rank, count in ranks.items() if rank > 5)
    total_traps = sum(ranks.values())
    outside_fraction = outside_top5 / total_traps if total_traps else 0.0

    print("\nTWO-MOVE TRAP PROBE")
    print(f"  positions scanned:        {scanned}")
    print(
        f"  with a real choice (>={MIN_LEGAL_MOVES} legal): {choiceful} ({choiceful / scanned:.1%})"
        if scanned
        else ""
    )
    print(f"  mean candidates examined: {statistics.fmean(candidates_seen):.1f}")
    print(f"  traps found:              {total_traps}")
    print(
        f"\n  prevalence, choiceful positions: {with_trap_choiceful}/{choiceful} "
        f"({prevalence:.1%})   <- headline"
    )
    print(f"  prevalence, all positions:       {with_trap}/{scanned} ({prevalence_all:.1%})")

    if total_traps:
        print(f"\n  {'rank':>6}{'traps':>8}{'share':>9}")
        for rank in sorted(ranks):
            print(f"  {rank:>6}{ranks[rank]:>8}{ranks[rank] / total_traps:>9.1%}")
        print(
            f"\n  outside Stockfish's top 5: {outside_top5}/{total_traps} ({outside_fraction:.1%})"
        )
        mates = sum(t["mate"] for t in all_traps)
        print(f"  traps that are forced mate: {mates}")

    # Pre-registered read, fixed before measurement.
    if prevalence < PREVALENCE_FLOOR:
        verdict = (
            f"STOP — two-move traps are rare ({prevalence:.1%} < "
            f"{PREVALENCE_FLOOR:.0%}). Depth 2 has almost nothing to find; "
            "ADR 010 generalises beyond its stated scope."
        )
    elif outside_fraction >= OUTSIDE_TOP5_FRACTION:
        verdict = (
            f"GO, WIDE — traps are common ({prevalence:.1%}) and "
            f"{outside_fraction:.1%} sit outside the top five. Depth 2 is justified "
            "and needs multipv 20 to see what it finds."
        )
    else:
        verdict = (
            f"GO, NARROW — traps are common ({prevalence:.1%}) but "
            f"{outside_fraction:.1%} sit outside the top five. Depth is the binding "
            "constraint; candidate width is not. Depth 2 at multipv 5."
        )
    print(f"\nVERDICT: {verdict}")

    summary = {
        "regime": args.regime,
        "scanned": scanned,
        "depth": args.depth,
        "multipv": args.multipv,
        "apparent_blunder_cp": APPARENT_BLUNDER_CP,
        "trap_payoff_cp": TRAP_PAYOFF_CP,
        "choiceful": choiceful,
        "min_legal_moves": MIN_LEGAL_MOVES,
        "positions_with_trap": with_trap,
        "positions_with_trap_choiceful": with_trap_choiceful,
        "prevalence": prevalence,
        "prevalence_all_positions": prevalence_all,
        "traps": total_traps,
        "rank_histogram": dict(sorted(ranks.items())),
        "outside_top5": outside_top5,
        "outside_top5_fraction": outside_fraction,
        "mean_candidates": statistics.fmean(candidates_seen) if candidates_seen else 0.0,
        "trap_positions": all_traps,
        "verdict": verdict,
        "cache_hits": cache.hits,
        "cache_misses": cache.misses,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
