"""Preregistered release gate for the product's Brilliant move label."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class BrilliantAuditConfig:
    source_month: str = "2025-07"
    seed: int = 20260811
    source_positions: int = 4_000_000
    corpus_moves: int = 50_000
    flag_sample: int = 100
    product_depth: int = 12
    product_multipv: int = 20
    validation_depth: int = 18
    max_frequency: float = 0.03
    min_precision: float = 0.90


@dataclass(frozen=True, slots=True)
class BrilliantGate:
    frequency: float
    precision: float
    frequency_passed: bool
    precision_passed: bool
    precision_status: Literal["pass", "fail", "inconclusive"]
    enabled: bool


@dataclass(frozen=True, slots=True)
class BrilliantAuditReport:
    source: str
    input_sha256: str
    model_sha256: str
    engine_identity: str
    config: BrilliantAuditConfig
    total_moves: int
    flagged: int
    validation_sample: int
    validated: int
    gate: BrilliantGate

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def evaluate_gate(
    total_moves: int,
    flagged: int,
    validated: int,
    config: BrilliantAuditConfig | None = None,
) -> BrilliantGate:
    """Evaluate both frozen gates; a small flag sample is always inconclusive."""
    audit = config or BrilliantAuditConfig()
    if total_moves < 0 or flagged < 0 or validated < 0:
        raise ValueError("audit counts cannot be negative")
    sample_size = min(flagged, audit.flag_sample)
    if validated > sample_size:
        raise ValueError("validated cannot exceed the sampled flags")

    frequency = flagged / total_moves if total_moves else 1.0
    enough = flagged >= audit.flag_sample
    precision = validated / sample_size if sample_size else 0.0
    frequency_passed = frequency < audit.max_frequency
    precision_passed = enough and precision >= audit.min_precision
    precision_status: Literal["pass", "fail", "inconclusive"] = (
        "pass" if precision_passed else "fail" if enough else "inconclusive"
    )
    return BrilliantGate(
        frequency=frequency,
        precision=precision,
        frequency_passed=frequency_passed,
        precision_passed=precision_passed,
        precision_status=precision_status,
        enabled=frequency_passed and precision_passed,
    )
