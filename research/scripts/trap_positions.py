"""Selecting trap positions from `data/trap_probe.json` — one implementation.

Both Plan 011 instruments must draw from *bit-identical* position pools: the stratified
comparison joins Maia's bait weight to the scorer's rank on `(fen, move)`, and any drift
between the two selections silently shrinks the join rather than failing. So the filter
lives here rather than being duplicated per script.

The filter is ADR 013's own caveat, applied. 26.2% of the probe's records have
`apparent_cp` at or below -9000, meaning the candidate already scores as
forced-mate-against, where "looks like a blunder" is not a meaningful description.
Restricting to real choices with a non-mate evaluation leaves 838 records over 215
unique positions; additionally excluding traps inside Stockfish's top five — the
population depth-1 multipv-5 structurally could not see — leaves 736 over **188 unique
FENs**, which is the pool ADR 015 measured and the ceiling Plan 011 plans around.
"""

from __future__ import annotations

import json
from pathlib import Path

MIN_LEGAL_MOVES = 8
MIN_APPARENT_CP = -9000

# The population depth-1 multipv-5 structurally could not see.
MIN_PROBE_RANK = 5


def load_positions(path: Path, limit: int, *, outside_top5: bool) -> list[dict]:
    """One record per unique FEN, filtered to genuine traps in genuine choices.

    Deterministic in file order, so a smaller `limit` is always a prefix of a larger
    one — that is what makes the 120 positions of ADR 014/015 a subset of Plan 011's
    188 and the paired comparisons valid.
    """
    records = json.loads(path.read_text())["trap_positions"]
    seen: set[str] = set()
    chosen: list[dict] = []
    for record in records:
        if record["legal_moves"] < MIN_LEGAL_MOVES:
            continue
        if record["apparent_cp"] <= MIN_APPARENT_CP:
            continue
        if outside_top5 and record["rank"] <= MIN_PROBE_RANK:
            continue
        if record["fen"] in seen:
            continue
        seen.add(record["fen"])
        chosen.append(record)
        if len(chosen) >= limit:
            break
    return chosen
