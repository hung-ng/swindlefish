"""The win-probability interface.

The central abstraction of the project. Stockfish's own WDL output, the Lichess
formula, and our fitted curve all implement this, which is what makes them
directly comparable — and that comparison is Plan 001's deliverable.

Returns expected score (P(win) + 0.5*P(draw)) rather than a WDL triple, matching
the objective the project optimises for. If separate draw probability is needed
later, add a `predict_wdl` method rather than changing this return type.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class WinProbModel(Protocol):
    """Evaluation, ratings and clocks -> probability the side to move actually wins."""

    name: str

    def predict(
        self,
        eval_cp: int,
        stm_rating: int,
        opp_rating: int,
        stm_clock: float,
        opp_clock: float,
        ply: int,
        time_control: str,
    ) -> float:
        """Expected score for the side to move, in [0, 1].

        Implementations that ignore some inputs (the Lichess formula depends only
        on eval_cp) still accept the full signature, so callers never need to know
        which model they hold.
        """
        ...


DEFAULT_COEFFICIENTS_PATH = Path("data/winprob_fit.json")


class FittedWinProb:
    """The fitted human curve — plan 001's primary deliverable.

    Unlike the baselines this one moves with rating and clock, which is the whole
    point: Phase 2 measured a curve at club level that is both flatter than the
    engine's and asymmetric under time pressure, and neither baseline can express
    either property.

    Coefficients are loaded from a versioned JSON artifact rather than hardcoded so
    a refit is a data change, not a code change.
    """

    name = "fitted"

    def __init__(self, coefficients, intercept: float) -> None:
        import numpy as np

        self._coefficients = np.asarray(coefficients, dtype=np.float64)
        self._intercept = float(intercept)

    @classmethod
    def load(cls, path: Path | str = DEFAULT_COEFFICIENTS_PATH) -> FittedWinProb:
        """Load a fitted artifact written by `scripts/fit_winprob.py`.

        The artifact lives under `data/`, which is deliberately not committed, so a
        fresh clone has no fitted model until one is built. That is a regeneration
        step, not a broken install — hence the explicit instruction rather than a
        bare `FileNotFoundError` from somewhere deep in the JSON reader.
        """
        from swindlefish.winprob.fit import FitResult

        resolved = Path(path)
        if not resolved.exists():
            raise FileNotFoundError(
                f"No fitted win-probability model at {resolved}.\n"
                "Artifacts under data/ are not committed; regenerate with:\n"
                "  uv run python research/scripts/extract_dataset.py\n"
                "  uv run python research/scripts/fit_winprob.py"
            )
        result = FitResult.from_json(resolved)
        return cls(result.coefficients, result.intercept)

    def predict(
        self,
        eval_cp: int,
        stm_rating: int = 1600,
        opp_rating: int = 1600,
        stm_clock: float = 300.0,
        opp_clock: float = 300.0,
        ply: int = 0,
        time_control: str = "",
        is_mate: bool = False,
    ) -> float:
        from swindlefish.winprob.fit import predict_one

        return predict_one(
            self._coefficients,
            self._intercept,
            eval_cp,
            stm_rating,
            opp_rating,
            stm_clock,
            opp_clock,
            is_mate,
        )
