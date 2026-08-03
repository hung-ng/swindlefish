"""Load sampled research positions and reproduce their clock strata."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import polars as pl

STRATA = 4


@dataclass(frozen=True, slots=True)
class RunPosition:
    """One sampled position from a measurement run."""

    fen: str
    played_uci: str
    stm_rating: int
    opp_rating: int
    stm_clock: float
    opp_clock: float
    base_seconds: float
    increment: float
    pressure: float
    eval_cp: int
    group: str
    time_control: str
    ply: int
    game_id: int
    clock_advantage: float
    stratum: int | None = None


@dataclass(frozen=True, slots=True)
class RunSummary:
    """A measurement run available in the data directory."""

    name: str
    path: str
    escapes: int
    controls: int


def load_run(path: Path) -> list[RunPosition]:
    """Read a run parquet and derive side-to-move clock advantage."""
    positions: list[RunPosition] = []
    for row in pl.read_parquet(path).iter_rows(named=True):
        positions.append(
            RunPosition(
                fen=row["fen"],
                played_uci=row["played_uci"],
                stm_rating=int(row["stm_rating"]),
                opp_rating=int(row["opp_rating"]),
                stm_clock=float(row["stm_clock"]),
                opp_clock=float(row["opp_clock"]),
                base_seconds=float(row["base_seconds"]),
                increment=float(row["increment"]),
                pressure=float(row["pressure"]),
                eval_cp=int(row["eval_cp"]),
                group=row["group"],
                time_control=row["time_control"],
                ply=int(row["ply"]),
                game_id=int(row["game_id"]),
                clock_advantage=float(row["stm_clock"]) - float(row["opp_clock"]),
            )
        )
    return positions


def assign_strata(positions: list[RunPosition]) -> list[RunPosition]:
    """Assign zero-indexed clock-advantage quartiles, lowest first."""
    if not positions:
        return []
    ordered = sorted(range(len(positions)), key=lambda index: positions[index].clock_advantage)
    size = len(ordered)
    assigned = list(positions)
    for rank, index in enumerate(ordered):
        assigned[index] = replace(positions[index], stratum=min(rank * STRATA // size, STRATA - 1))
    return assigned


def list_runs(data_dir: Path) -> list[RunSummary]:
    """Return each compatible measurement parquet under ``data_dir``."""
    directory = Path(data_dir)
    if not directory.is_dir():
        return []
    summaries: list[RunSummary] = []
    for path in sorted(directory.glob("*.parquet")):
        try:
            frame = pl.read_parquet(path, columns=["group"])
        except Exception:  # noqa: BLE001
            continue
        counts = frame["group"].value_counts()
        by_group = {row["group"]: row["count"] for row in counts.iter_rows(named=True)}
        summaries.append(
            RunSummary(
                name=path.stem,
                path=str(path),
                escapes=int(by_group.get("escape", 0)),
                controls=int(by_group.get("control", 0)),
            )
        )
    return summaries
