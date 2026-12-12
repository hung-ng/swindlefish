"""Record definitions for the win-probability fitting dataset.

Convention, applied at ingestion and relied on everywhere downstream:
**everything is from the side-to-move point of view**, never White's. Evaluations,
results and win probabilities all follow this. Flipping once here removes a whole
class of sign errors later.
"""

from __future__ import annotations

from dataclasses import dataclass

# Centipawn value a forced mate is clamped to when a scalar eval is required.
#
# Resolved in ADR 018: mate positions *do* belong in the fit, but need their own
# features rather than this scalar alone. Collapsing mate to ±10000 and then clamping
# to ±1000 made it the same model input as a ten-pawn deficit, which scores
# differently (0.091 actual against 0.133 predicted when mated against). The signed
# `is_mate` indicator and its clock interactions carry that distinction now; this
# constant is still the scalar the curve's `eval` term sees.
MATE_CP = 10_000


@dataclass(frozen=True, slots=True)
class PositionRecord:
    """One position from an annotated Lichess game.

    The unit of the fitting dataset. `result` is the target variable.
    """

    eval_cp: int | None
    """Centipawns, side-to-move POV. None when the position is a forced mate."""

    mate_in: int | None
    """Signed distance to mate, side-to-move POV. Mutually exclusive with eval_cp."""

    stm_rating: int
    opp_rating: int

    stm_clock: float
    """Seconds remaining for the side to move."""

    opp_clock: float

    ply: int

    time_control: str
    """Base+increment as given in the PGN, e.g. "300+0"."""

    result: float
    """Game result from the side-to-move POV: 1.0 win, 0.5 draw, 0.0 loss."""

    termination: str = ""
    """PGN termination tag, normally ``Normal`` or ``Time forfeit``."""

    fen: str | None = None
    """FEN before the move, populated by the opt-in replay extractor."""

    move_uci: str | None = None
    """Played move in UCI notation, populated by the opt-in replay extractor."""

    def __post_init__(self) -> None:
        if (self.eval_cp is None) == (self.mate_in is None):
            raise ValueError("exactly one of eval_cp or mate_in must be set")
        if self.result not in (0.0, 0.5, 1.0):
            raise ValueError(f"result must be 0.0, 0.5 or 1.0, got {self.result}")

    @property
    def eval_scalar(self) -> int:
        """Evaluation as a single clamped centipawn number, for bucketing and fitting."""
        if self.eval_cp is not None:
            return self.eval_cp
        assert self.mate_in is not None
        return MATE_CP if self.mate_in > 0 else -MATE_CP
