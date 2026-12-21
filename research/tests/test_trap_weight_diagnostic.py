"""The divergence flag must read Stockfish's rank of the bait, not the opponent's.

The flag used to read `truncated.reply_rank`, the bait's place in the *current
opponent's* reply distribution. Under `--opponent maia` that is Maia's own rank, so
"high Maia mass, bait outside the engine's top 3" became "high Maia mass, bait outside
Maia's top 3", which is nearly a contradiction. ADRs 016 and 017 read it as
Stockfish's rank (ADR 024).
"""

from __future__ import annotations

import sys
from pathlib import Path

import chess
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from trap_weight_diagnostic import (  # noqa: E402
    DIVERGENCE_STOCKFISH_RANK,
    HUMAN_BAIT_RATE,
    is_divergent,
    measure_position,
    stockfish_rank_source,
)

from swindlefish.engines.stockfish import Score  # noqa: E402

# Before the trap: 1.e4 played, Black to move. The trap is ...d5; White's natural
# reply is the only capture on the board, exd5.
ROW = {
    "fen": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    "move": "d7d5",
    "depth2_rank": None,
}
BAIT = chess.Move.from_uci("e4d5")


def _after() -> chess.Board:
    board = chess.Board(ROW["fen"])
    board.push(chess.Move.from_uci(ROW["move"]))
    return board


def _ordered_with(bait_place: int) -> list[chess.Move]:
    """Every legal reply, with the bait at 1-based `bait_place`."""
    others = [move for move in _after().legal_moves if move != BAIT]
    return [*others[: bait_place - 1], BAIT, *others[bait_place - 1 :]]


class FakeStockfish:
    """Ranks every legal reply in a fixed order and records what it was asked."""

    identity = "Stockfish 19"

    def __init__(self, bait_place: int) -> None:
        self.order = _ordered_with(bait_place)
        self.requests: list[int] = []

    def candidates(self, board, multipv, depth):
        self.requests.append(multipv)
        return [(move, Score.from_cp(-10 * i)) for i, move in enumerate(self.order[:multipv])]


class FakeOpponent:
    """An opponent whose own ranking puts the bait at `bait_place` with `weight`."""

    def __init__(self, bait_place: int, weight: float) -> None:
        self.order = _ordered_with(bait_place)
        self.weight = weight

    def replies(self, board, rating, clock, top_k):
        # Twice the bait's weight above it, an even share of what is left below it.
        place = self.order.index(BAIT)
        above = 2 * self.weight
        below = (1.0 - place * above - self.weight) / (len(self.order) - place - 1)
        assert above > self.weight > below > 0
        weights = [above] * place + [self.weight] + [below] * (len(self.order) - place - 1)
        top = list(zip(self.order, weights, strict=True))[:top_k]
        total = sum(weight for _, weight in top)
        return {move: weight / total for move, weight in top}


def _measure(stockfish_place: int, opponent_place: int, weight: float) -> dict:
    engine = FakeStockfish(stockfish_place)
    opponent = FakeOpponent(opponent_place, weight)
    record = measure_position(ROW, engine, opponent, depth=12, top_k=20)
    assert record is not None
    return record


class TestDivergenceReadsStockfish:
    def test_maia_favourite_that_stockfish_ranks_low_is_divergent(self):
        # The case Plan 012 exists to find. The old flag read the opponent's rank 1,
        # called it the engine's, and declared the bait convergent.
        record = _measure(stockfish_place=7, opponent_place=1, weight=0.5)

        assert record["stockfish_rank"] == 7
        assert record["truncated"]["reply_rank"] == 1
        assert record["divergent"] is True

    def test_bait_stockfish_ranks_highly_is_not_divergent(self):
        # The old flag read the opponent's rank 9 and called this divergent.
        record = _measure(stockfish_place=2, opponent_place=9, weight=0.05)

        assert record["stockfish_rank"] == 2
        assert record["truncated"]["reply_rank"] == 9
        assert record["divergent"] is False

    def test_stockfish_ranks_every_legal_reply(self):
        engine = FakeStockfish(bait_place=25)
        record = measure_position(ROW, engine, FakeOpponent(1, 0.5), depth=12, top_k=20)

        legal = _after().legal_moves.count()
        assert engine.requests[-1] == legal
        assert record["stockfish_rank"] == 25
        assert record["stockfish_legal_replies"] == legal


@pytest.mark.parametrize("duplicate", [True, False])
def test_incomplete_reply_ranking_fails_even_when_bait_is_present(duplicate):
    engine = FakeStockfish(1)
    if duplicate:
        engine.order[-1] = engine.order[0]
    else:
        engine.order.pop()
    with pytest.raises(ValueError, match="Incomplete Stockfish"):
        measure_position(ROW, engine, FakeOpponent(1, 0.5), depth=12, top_k=20)


class TestIsDivergent:
    @pytest.mark.parametrize(
        ("weight", "rank", "expected"),
        [
            (HUMAN_BAIT_RATE, DIVERGENCE_STOCKFISH_RANK + 1, True),
            (HUMAN_BAIT_RATE, DIVERGENCE_STOCKFISH_RANK, False),
            (HUMAN_BAIT_RATE - 1e-9, 30, False),
        ],
    )
    def test_both_thresholds_are_inclusive_as_pre_registered(self, weight, rank, expected):
        assert is_divergent(weight, rank) is expected


def test_output_names_the_rank_source():
    assert stockfish_rank_source(FakeStockfish(1), depth=12) == {
        "field": "stockfish_rank",
        "engine": "Stockfish 19",
        "depth": 12,
        "replies_ranked": "every legal reply",
    }
