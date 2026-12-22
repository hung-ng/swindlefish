"""Compare human and engine move rankings on matched escape and control positions."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import chess
import polars as pl

from swindlefish.engines.stockfish import StockfishEngine
from swindlefish.opponent import (
    BASE_TEMPERATURE_CP,
    RATING_SLOPE,
    SCRAMBLE_GAIN,
    StockfishNoise,
)
from swindlefish.scoring import GameContext, MoveScore, rank_candidates
from swindlefish.winprob.model import WinProbModel

PRIMARY_MIN_PRESSURE = 0.5
PRIMARY_MIN_CLOCK_SECONDS = 120.0
SECONDARY_MAX_PRESSURE = 0.1


def load_temperature_params(path: Path) -> dict[str, float]:
    """Use the held-out fit from ADR 006 when it is available."""
    defaults = {
        "base_cp": BASE_TEMPERATURE_CP,
        "rating_slope": RATING_SLOPE,
        "scramble_gain": SCRAMBLE_GAIN,
    }
    if not path.exists():
        print(f"{path} not found — using hand-set temperature", file=sys.stderr)
        return defaults
    stored = json.loads(path.read_text())["fitted"]
    return {key: float(stored[key]) for key in defaults}


def auc(positive: list[float], negative: list[float]) -> float:
    """Probability a random positive value outranks a random negative value."""
    if not positive or not negative:
        return 0.5
    wins = 0.0
    for positive_value in positive:
        for negative_value in negative:
            if positive_value > negative_value:
                wins += 1.0
            elif positive_value == negative_value:
                wins += 0.5
    return wins / (len(positive) * len(negative))


def select(frame: pl.DataFrame, regime: str) -> pl.DataFrame:
    """Select the clock regime whose opponent-model validity is being tested."""
    if regime == "primary":
        return frame.filter(
            (pl.col("pressure") > PRIMARY_MIN_PRESSURE)
            & (pl.col("stm_clock") > PRIMARY_MIN_CLOCK_SECONDS)
        )
    if regime == "secondary":
        return frame.filter(pl.col("pressure") < SECONDARY_MAX_PRESSURE)
    raise ValueError(f"unknown regime {regime!r}")


def limit_per_group(frame: pl.DataFrame, limit: int | None) -> pl.DataFrame:
    """Limit without dropping controls merely because escapes are stored first."""
    if limit is None:
        return frame
    groups = [frame.filter(pl.col("group") == group).head(limit) for group in ("escape", "control")]
    return pl.concat(groups)


class ScoringPosition:
    """Keep the root search fixed while changing reply width or temperature."""

    def __init__(
        self, row: dict, engine: StockfishEngine, winprob: WinProbModel, *, multipv: int, depth: int
    ) -> None:
        self.board = chess.Board(row["fen"])
        self.row = row
        self._ctx = GameContext(
            stm_rating=row["stm_rating"],
            opp_rating=row["opp_rating"],
            stm_clock=row["stm_clock"],
            opp_clock=row["opp_clock"],
            base_seconds=row["base_seconds"],
            increment=row["increment"],
            ply=row.get("ply", 0),
        )
        self._engine = engine
        self._winprob = winprob
        self._depth = depth
        self._candidates = engine.candidates(self.board, multipv=multipv, depth=depth)

    @property
    def engine_best(self) -> chess.Move:
        return self._candidates[0][0]

    def top_three(self, ranked: list[MoveScore]) -> tuple[bool, bool]:
        """Did the engine and practical rankings include the played move?"""
        played = chess.Move.from_uci(self.row["played_uci"])
        return (
            any(move == played for move, _ in self._candidates[:3]),
            any(item.move == played for item in ranked[:3]),
        )

    def rank(self, top_k: int, temperature: dict[str, float] | None = None) -> list[MoveScore]:
        opponent = StockfishNoise(
            engine=self._engine,
            base_seconds=self._ctx.base_seconds,
            increment=self._ctx.increment,
            depth=self._depth,
            **(temperature or {}),
        )
        return rank_candidates(
            self.board,
            self._ctx,
            self._candidates,
            engine=self._engine,
            opponent=opponent,
            winprob=self._winprob,
            top_k=top_k,
            depth=self._depth,
        )


def top_three_rates(hits: list[tuple[bool, bool]]) -> tuple[float, float]:
    """Fraction of played escapes in each method's top three moves."""
    if not hits:
        return 0.0, 0.0
    engine, practical = zip(*hits, strict=True)
    return sum(engine) / len(hits), sum(practical) / len(hits)
