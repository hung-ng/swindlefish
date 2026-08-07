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
    """Stockfish's own win/draw/loss model — the curve Plan 001 argues is wrong.

    Implemented from the coefficients Stockfish publishes in `uci.cpp` rather than
    by launching the engine. The WDL model is a pure function of centipawn score
    and material count, so a subprocess would add a dependency and a great deal of
    latency to reproduce arithmetic that fits in twenty lines. Phase 4 still needs
    the real binary for *search*; this is only the scoring curve.

    The model: `win_rate_ratio(cp, m) = 1 / (1 + exp(-(cp - a(m)) / b(m)))`, where
    `a` and `b` are cubics in material `m` (normalised to m/58). Draws are folded
    into an expected score to satisfy `WinProbModel`.

    This is calibrated to **engine self-play at 60+0.6s**, which is exactly why it
    is the wrong currency for human play — the point Phase 2 measured. It is here
    as the baseline to beat, not as a model to use.
    """

    name = "stockfish-wdl"

    # Stockfish 16 `UCI::win_rate_model` coefficients.
    AS = (-37.45051876, 121.19101539, -132.78783573, 420.70576692)
    BS = (90.26261072, -137.26549898, 71.10130540, 51.35259597)

    # Material at the start of a game, in Stockfish's own units:
    # 9*Q + 5*R + 3*B + 3*N + P, doubled for both sides. Positions in the fitting
    # set have no board, so material is fixed at the opening value. That biases the
    # curve slightly for endgames, and is noted rather than hidden: the comparison
    # Phase 3 needs is against the curve as commonly cited.
    DEFAULT_MATERIAL = 58

    def _win_rate(self, eval_cp: int, material: int) -> float:
        """P(win) for the side to move, in [0, 1]."""
        m = max(10, min(78, material)) / 58.0
        a = (((self.AS[0] * m + self.AS[1]) * m + self.AS[2]) * m) + self.AS[3]
        b = (((self.BS[0] * m + self.BS[1]) * m + self.BS[2]) * m) + self.BS[3]
        # Stockfish clamps the score it feeds the model to +/-4000cp.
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
