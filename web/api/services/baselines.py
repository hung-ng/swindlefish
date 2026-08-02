"""Free features that every practical score must be read against.

ADR 011 found that clock advantage alone separates escapes from
severity-matched controls at AUC 0.808, against the full pipeline's 0.822.
This module deliberately has no engine dependency, so these measurements remain
available while scoring is pending or unavailable.
"""

from __future__ import annotations

from dataclasses import dataclass

from swindlefish.delta import pressure

SCRAMBLE_AUC: dict[str, float] = {
    "clock_advantage": 0.808,
    "ply": 0.590,
    "pressure": 0.551,
    "eval_cp": 0.498,
    "rating_advantage": 0.483,
}


@dataclass(frozen=True, slots=True)
class Baseline:
    """One free feature, with the AUC that establishes its context."""

    key: str
    label: str
    value: float | None
    scramble_auc: float | None = None
    note: str | None = None


def compute_baselines(
    *,
    stm_clock: float,
    opp_clock: float,
    stm_rating: int,
    opp_rating: int,
    ply: int,
    base_seconds: float,
    increment: float,
    eval_cp: int | None,
) -> list[Baseline]:
    """Return one position's free features, strongest baseline first."""
    return [
        Baseline(
            key="clock_advantage",
            label="Clock advantage (s)",
            value=float(stm_clock) - float(opp_clock),
            scramble_auc=SCRAMBLE_AUC["clock_advantage"],
        ),
        Baseline(
            key="eval_cp",
            label="Stockfish eval (cp)",
            value=None if eval_cp is None else float(eval_cp),
            scramble_auc=SCRAMBLE_AUC["eval_cp"],
            note=None if eval_cp is not None else "Source PGN carries no evaluation",
        ),
        Baseline(
            key="ply",
            label="Ply",
            value=float(ply),
            scramble_auc=SCRAMBLE_AUC["ply"],
        ),
        Baseline(
            key="pressure",
            label="Time resource",
            value=pressure(stm_clock, base_seconds, increment),
            scramble_auc=SCRAMBLE_AUC["pressure"],
        ),
        Baseline(
            key="rating_advantage",
            label="Rating advantage",
            value=float(stm_rating) - float(opp_rating),
            scramble_auc=SCRAMBLE_AUC["rating_advantage"],
        ),
    ]
