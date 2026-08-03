"""Browse measurement runs and open their sampled positions."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException

from web.api.models import RunPositionOut, RunSummaryOut
from web.api.services.runs import assign_strata, list_runs, load_run

router = APIRouter(prefix="/api/runs", tags=["runs"])
DATA_DIR = Path("data")


@router.get("")
def runs() -> dict[str, list[RunSummaryOut]]:
    return {
        "runs": [
            RunSummaryOut.model_validate(summary, from_attributes=True)
            for summary in list_runs(DATA_DIR)
        ]
    }


@router.get("/{name}")
def run_positions(name: str) -> dict[str, list[RunPositionOut]]:
    path = DATA_DIR / f"{name}.parquet"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"no run {name!r}")
    return {
        "positions": [
            RunPositionOut.model_validate(position, from_attributes=True)
            for position in assign_strata(load_run(path))
        ]
    }
