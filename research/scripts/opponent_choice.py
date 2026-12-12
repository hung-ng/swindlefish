"""Build an opponent model by name — shared by the Plan 010 instruments.

The instruments that measured ADR 014 hard-coded `StockfishNoise`. Plan 010's whole
question is what changes under a different opponent model, so the choice becomes a
command-line flag with one construction path.
"""

from __future__ import annotations

from swindlefish.engines.stockfish import StockfishEngine
from swindlefish.opponent import MaiaOpponent, OpponentModel, StockfishNoise, TemptedNoise

OPPONENT_CHOICES = ("stockfish-noise", "tempted-noise", "maia")
DEFAULT_OPPONENT = "stockfish-noise"

# `replies(top_k=...)` is how every model expresses its support width, so an
# "untruncated" policy is just a `top_k` no position can reach. A chess position has at
# most 218 legal moves, so this bounds every support without special-casing any model:
# `StockfishNoise` clamps to the legal move count via multipv, and `MaiaOpponent`
# returns its policy over all legal moves. Plan 010's Phase 1 criteria read the
# untruncated numbers; the truncated ones feed its truncation diagnostic.
UNTRUNCATED_TOP_K = 256


def build_opponent(name: str, engine: StockfishEngine, params: dict[str, float]) -> OpponentModel:
    """`params` are the fitted temperature parameters; Maia has none to fit.

    Callers must `close()` the result: the Stockfish-backed models share `engine`
    (their close is a no-op), but `MaiaOpponent` owns its lc0 pool.
    """
    if name == "stockfish-noise":
        return StockfishNoise(engine=engine, **params)
    if name == "tempted-noise":
        return TemptedNoise(engine=engine, **params)
    if name == "maia":
        return MaiaOpponent()
    raise ValueError(f"unknown opponent model {name!r}; choose from {OPPONENT_CHOICES}")


def engine_identities(engine: StockfishEngine, opponent: OpponentModel) -> dict[str, str]:
    """The binaries behind one run, each as its own UCI `id name` reported it.

    Written into each instrument's output so a result can be traced to the engine
    versions that produced it. The August 2026 outputs carry no such record, which
    is why ADR 024 could not say which lc0 built them.
    """
    identities = {"stockfish": engine.identity}
    if isinstance(opponent, MaiaOpponent):
        lc0 = opponent.identity
        if lc0 is not None:
            identities["lc0"] = lc0
    return identities


def routed_output(default: str, opponent: str) -> str:
    """Keep the historical filename for the default model, suffix the others."""
    if opponent == DEFAULT_OPPONENT:
        return default
    stem, dot, suffix = default.rpartition(".")
    return f"{stem}_{opponent.replace('-', '_')}{dot}{suffix}"
