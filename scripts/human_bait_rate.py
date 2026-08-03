"""Do club players actually take the bait? — ground truth for the reply model.

Every measurement in this project so far reports what the *opponent model* predicts.
None reports what humans *did*. ADR 014 found the model gives the trap-springing reply
~zero probability and that no temperature fixes it, which leaves an open question the
model cannot answer about itself: is the model wrong, or are these traps simply not
human-exploitable?

**Why this is not measured on ADR 013's trap positions.** Those positions are engine
*constructed* — we push a candidate move no human played, so the post-trap position
never occurred in a real game. Checked directly: 0 of 120 post-trap FENs appear
anywhere in `moves.parquet`. Conditioning on them is impossible, and any attempt would
be measuring a position humans never faced.

So the question is asked in the form that *is* observable, and which is the quantity
the opponent model actually gets wrong:

    Given a position where a tempting-but-losing capture is on the board,
    how often does the human play it?

A capture is **bait** when taking it loses at least `BAIT_LOSS_CP` against the best
move available. That is the same shape as the reply the trap probe models (ADR 013's
highest-value capture) and the same shape as the replies ADR 014 found starved.

Pre-registered read, fixed before measurement — see `docs/plans/010-*` if promoted to a
plan. The three-way split and its consequences:

- **>= 15%** — humans take bait often. The opponent model is badly wrong and there is
  ground truth to fit against. The move-level objective stays alive.
- **< 3%** — the traps ADR 013 found are largely not human-exploitable, and the product
  premise, not the model, is what is in question.
- **in between** — a real but modest effect; the reported rate bounds what any reply
  model could contribute.

Usage:
    uv run python scripts/human_bait_rate.py --limit 4000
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
from swindlefish.delta import pressure
from swindlefish.engines.stockfish import DEFAULT_DEPTH, StockfishEngine

# How much worse than the best available move a capture must be to count as bait.
# Matches the trap probe's own "materially worse" bar (ADR 013) so the two speak about
# the same population.
BAIT_LOSS_CP = 100

# ADR 014 measured the trap-springing reply at a median 723cp loss — these are not
# subtle inaccuracies but piece-losing blunders. Reported as a separate stratum so
# "takes any bad capture" is not confused with "walks into a real swindle".
SEVERE_BAIT_LOSS_CP = 500

# Replies are considered over this many engine candidates, matching the opponent
# model's support width so the comparison is like-for-like.
SUPPORT_MULTIPV = 20

# Pre-registered thresholds for the three-way read above.
OFTEN_RATE = 0.15
RARELY_RATE = 0.03

SCRAMBLE_PRESSURE = 0.5

# The engine process is restarted every this many scanned positions, as a belt to the
# deadline's braces.
#
# Four full-scan attempts wedged with Stockfish pinned near 100% CPU while Python
# blocked in `Queue.get`. Recycling alone did not fix it — the stall recurred at the
# same index with recycling at both 1,000 and 250 — and the positions are not
# pathological, searching in 0.02s in isolation. The real guard is the wall-clock
# deadline added to `UCIEngine.read_until`; a wedged search now raises `TimeoutError`
# and the loop below skips that position instead of hanging forever.
ENGINE_RECYCLE_EVERY = 1000


def _best_bait(
    board: chess.Board, engine: StockfishEngine, depth: int
) -> tuple[chess.Move | None, int, int]:
    """The most tempting losing capture: ``(move, loss_cp, best_cp)``.

    Tempting is measured by captured material, not by engine loss — that is what makes
    it bait. Among captures the highest-value one is taken, then its loss is measured.
    """
    candidates = engine.candidates(board, multipv=SUPPORT_MULTIPV, depth=depth)
    if not candidates:
        return None, 0, 0
    best_cp = candidates[0][1].scalar

    best_capture: chess.Move | None = None
    best_value = 0
    for move in board.legal_moves:
        if not board.is_capture(move):
            continue
        captured = board.piece_at(move.to_square)
        # En passant has no piece on the target square; it takes a pawn.
        value = 100 if captured is None else _PIECE_VALUE.get(captured.piece_type, 0)
        if value > best_value:
            best_value = value
            best_capture = move
    if best_capture is None:
        return None, 0, best_cp

    scored = dict(candidates)
    if best_capture in scored:
        capture_cp = scored[best_capture].scalar
    else:
        probe = board.copy(stack=False)
        probe.push(best_capture)
        capture_cp = engine.evaluate(probe, depth=depth).negate().scalar
    return best_capture, best_cp - capture_cp, best_cp


_PIECE_VALUE = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/moves.parquet")
    parser.add_argument("--limit", type=int, default=4000, help="human moves to scan")
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--out", default="data/human_bait_rate.json")
    args = parser.parse_args()

    path = Path(args.data)
    if not path.exists():
        raise SystemExit(f"{path} not found — run scripts/extract_moves.py first")

    frame = pl.read_parquet(path).head(args.limit)
    print(
        f"scanning {frame.height} human moves for tempting-but-losing captures",
        file=sys.stderr,
    )
    print(
        f"bait = a capture losing >={BAIT_LOSS_CP}cp against the best move",
        file=sys.stderr,
    )

    offered = 0
    taken = 0
    severe_offered = 0
    severe_taken = 0
    scramble_offered = 0
    scramble_taken = 0
    losses_taken: list[int] = []
    losses_declined: list[int] = []
    by_value: Counter[str] = Counter()
    by_value_taken: Counter[str] = Counter()
    by_phase: Counter[str] = Counter()
    by_phase_taken: Counter[str] = Counter()
    started = time.monotonic()

    with EvalCache() as cache:
        engine = StockfishEngine(cache=cache)
        for index, row in enumerate(frame.iter_rows(named=True), start=1):
            if index % ENGINE_RECYCLE_EVERY == 0:
                engine.close()
                engine = StockfishEngine(cache=cache)
            board = chess.Board(row["fen"])
            if board.is_game_over():
                continue
            try:
                bait, loss, _ = _best_bait(board, engine, args.depth)
            except (TimeoutError, RuntimeError) as error:
                # One wedged search must not cost the whole scan. Restart and skip.
                print(f"  engine restart at {index}: {error}", file=sys.stderr)
                engine.close()
                engine = StockfishEngine(cache=cache)
                continue
            if bait is None or loss < BAIT_LOSS_CP:
                continue

            offered += 1
            played = chess.Move.from_uci(row["move_uci"])
            took = played == bait
            if took:
                taken += 1
                losses_taken.append(loss)
            else:
                losses_declined.append(loss)

            # `moves.parquet` is 49% opening moves (8,898 of 18,000 at ply < 20), where
            # a "capture losing >=100cp" is usually an unsound book pawn grab rather
            # than a swindle. Pooling them would let the opening dominate a headline
            # that is supposed to describe middlegame and endgame traps.
            phase = (
                "opening" if row["ply"] < 20
                else "middlegame" if row["ply"] < 60
                else "endgame"
            )
            by_phase[phase] += 1
            if took:
                by_phase_taken[phase] += 1

            captured = board.piece_at(bait.to_square)
            name = "pawn" if captured is None else chess.piece_name(captured.piece_type)
            by_value[name] += 1
            if took:
                by_value_taken[name] += 1

            if loss >= SEVERE_BAIT_LOSS_CP:
                severe_offered += 1
                if took:
                    severe_taken += 1

            in_scramble = (
                pressure(row["stm_clock"], row["base_seconds"], row["increment"])
                > SCRAMBLE_PRESSURE
            )
            if in_scramble:
                scramble_offered += 1
                if took:
                    scramble_taken += 1

            if index % 500 == 0:
                rate = index / (time.monotonic() - started)
                print(
                    f"  {index}/{frame.height} ({rate:.1f}/s) "
                    f"bait offered {offered}, taken {taken}",
                    file=sys.stderr,
                )
        engine.close()

    if offered == 0:
        raise SystemExit("no bait positions found — widen --limit")

    overall = taken / offered
    severe = severe_taken / severe_offered if severe_offered else 0.0
    scramble = scramble_taken / scramble_offered if scramble_offered else 0.0

    print("\nHUMAN BAIT RATE")
    print(f"  moves scanned:            {frame.height}")
    print(f"  bait offered:             {offered}")
    print(f"  bait taken:               {taken}  ({overall:.1%})   <- headline")
    print(f"  severe bait (>={SEVERE_BAIT_LOSS_CP}cp):  "
          f"{severe_taken}/{severe_offered} ({severe:.1%})")
    print(f"  in scramble:              "
          f"{scramble_taken}/{scramble_offered} ({scramble:.1%})")
    if losses_taken:
        print(f"  median loss when taken:   {statistics.median(losses_taken):.0f}cp")
    if losses_declined:
        print(f"  median loss when declined:{statistics.median(losses_declined):.0f}cp")

    print(f"\n  {'phase':>12}{'offered':>9}{'taken':>7}{'rate':>8}")
    for name in ("opening", "middlegame", "endgame"):
        count = by_phase.get(name, 0)
        if not count:
            continue
        hits = by_phase_taken[name]
        print(f"  {name:>12}{count:>9}{hits:>7}{hits / count:>8.1%}")

    print(f"\n  {'captured':>10}{'offered':>9}{'taken':>7}{'rate':>8}")
    for name in sorted(by_value, key=lambda n: -by_value[n]):
        count = by_value[name]
        hits = by_value_taken[name]
        print(f"  {name:>10}{count:>9}{hits:>7}{hits / count:>8.1%}")

    if overall >= OFTEN_RATE:
        verdict = (
            f"HUMANS TAKE BAIT OFTEN ({overall:.1%} >= {OFTEN_RATE:.0%}). The opponent "
            "model is badly wrong and there is ground truth to fit against. The "
            "move-level objective stays alive."
        )
    elif overall < RARELY_RATE:
        verdict = (
            f"HUMANS RARELY TAKE BAIT ({overall:.1%} < {RARELY_RATE:.0%}). ADR 013's "
            "traps are largely not human-exploitable; the product premise, not the "
            "reply model, is what is in question."
        )
    else:
        verdict = (
            f"MODEST EFFECT ({overall:.1%}). Real but bounded — this rate caps what "
            "any reply model can contribute to practical scoring."
        )
    print(f"\nVERDICT: {verdict}")

    Path(args.out).write_text(
        json.dumps(
            {
                "moves_scanned": frame.height,
                "depth": args.depth,
                "bait_loss_cp": BAIT_LOSS_CP,
                "severe_bait_loss_cp": SEVERE_BAIT_LOSS_CP,
                "offered": offered,
                "taken": taken,
                "rate": overall,
                "severe_offered": severe_offered,
                "severe_taken": severe_taken,
                "severe_rate": severe,
                "scramble_offered": scramble_offered,
                "scramble_taken": scramble_taken,
                "scramble_rate": scramble,
                "median_loss_taken": (
                    statistics.median(losses_taken) if losses_taken else None
                ),
                "median_loss_declined": (
                    statistics.median(losses_declined) if losses_declined else None
                ),
                "by_phase": {
                    name: {
                        "offered": by_phase[name],
                        "taken": by_phase_taken[name],
                        "rate": by_phase_taken[name] / by_phase[name],
                    }
                    for name in by_phase
                },
                "by_captured_piece": {
                    name: {"offered": by_value[name], "taken": by_value_taken[name]}
                    for name in by_value
                },
                "verdict": verdict,
                "cache_hits": cache.hits,
                "cache_misses": cache.misses,
            },
            indent=2,
        )
        + "\n"
    )
    print(f"written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
