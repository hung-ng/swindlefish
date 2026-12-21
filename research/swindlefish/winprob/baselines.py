"""Baseline win-probability models — the things our fitted curve must beat.

Both are rating- and clock-independent, which is precisely the limitation the
fitted curve exists to remove. They implement the same protocol as the fitted
model so the comparison is like-for-like.
"""

from __future__ import annotations

import math


class LichessFormula:
    """Lichess's published centipawn -> win% conversion.

    Win% = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)

    Human-calibrated, which makes it a much better baseline than Stockfish WDL.
    But it is a *single fixed curve*: no rating, no clock. Modelling time pressure
    requires the curve to move with both, so this is a starting point rather than
    a destination.
    """

    name = "lichess-formula"
    K = 0.00368208

    def predict(
        self,
        eval_cp: int,
        stm_rating: int = 0,
        opp_rating: int = 0,
        stm_clock: float = 0.0,
        opp_clock: float = 0.0,
        ply: int = 0,
        time_control: str = "",
    ) -> float:
        # Unused arguments are deliberate: this model has no rating or clock axis.
        # Keeping the full signature lets callers stay agnostic about which model
        # they hold.
        return 1.0 / (1.0 + math.exp(-self.K * eval_cp))


class StockfishWDL:
    """Historical fixed-material comparator for reproducing earlier studies.

    The original calculation passes published centipawns directly to a
    material-based logistic curve. Stockfish 16 instead uses internal
    evaluation units and ply. Keep this calculation stable for paired
    comparisons and report the version-specific formula separately.
    """

    name = "stockfish-wdl"

    # Frozen coefficients used in the original study.
    AS = (-37.45051876, 121.19101539, -132.78783573, 420.70576692)
    BS = (90.26261072, -137.26549898, 71.10130540, 51.35259597)

    # The historical comparison used 58 for every position.
    DEFAULT_MATERIAL = 58

    def _win_rate(self, eval_cp: int, material: int) -> float:
        """P(win) for the side to move, in [0, 1]."""
        m = max(10, min(78, material)) / 58.0
        a = (((self.AS[0] * m + self.AS[1]) * m + self.AS[2]) * m) + self.AS[3]
        b = (((self.BS[0] * m + self.BS[1]) * m + self.BS[2]) * m) + self.BS[3]
        x = max(-4000.0, min(4000.0, float(eval_cp)))
        return 1.0 / (1.0 + math.exp((a - x) / b))

    def predict(
        self,
        eval_cp: int,
        stm_rating: int = 0,
        opp_rating: int = 0,
        stm_clock: float = 0.0,
        opp_clock: float = 0.0,
        ply: int = 0,
        time_control: str = "",
        material: int | None = None,
    ) -> float:
        m = self.DEFAULT_MATERIAL if material is None else material
        win = self._win_rate(eval_cp, m)
        loss = self._win_rate(-eval_cp, m)
        draw = 1.0 - win - loss
        return win + 0.5 * draw
