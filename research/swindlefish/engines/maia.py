"""Maia move distributions via lc0.

Maia is a set of Leela networks trained to *predict the move a human of a given
rating actually plays*, not to play well. Reading its policy head at a single node
gives the human move distribution the project needs; running an actual search would
turn it back into a strong engine and destroy the property we want.

The rating axis is the weights file: `maia-1500.pb.gz` models a 1500 player. There
is no clock axis, which is the gap Plan 001 Phase 4 exists to measure.

**One process per rating.** Loading a network costs ~1s, so a fresh process per
position would dominate everything. `MaiaPool` keeps a warm process per weights file
and reuses it across positions.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import TracebackType

import chess

from swindlefish.engines.base import EnginePool, UCIEngine

# Maia ships these ratings and no others. The gaps at both ends matter: a shifted
# rating outside this range cannot be modelled, which is the censoring Phase 4 has
# to work around rather than silently clamp.
MAIA_RATINGS = (1100, 1200, 1300, 1400, 1500, 1600, 1700, 1800, 1900)

DEFAULT_WEIGHTS_DIR = Path("engines/weights")

# lc0's VerboseMoveStats lines look like:
#   info string e2e4  (322 ) N: 0 (+ 0) (P: 50.22%) (WL: ...) ...
# The move and its prior P are the only fields needed.
_MOVE_STATS_RE = re.compile(r"^info string\s+(\S+)\s+\(\s*\d+\s*\)\s+N:.*?\(P:\s*([\d.]+)%\)")


class MaiaEngine(UCIEngine):
    """A single warm lc0 process pinned to one Maia network."""

    def __init__(self, weights: Path | str, backend: str = "eigen") -> None:
        self.weights = Path(weights)
        if not self.weights.exists():
            raise FileNotFoundError(
                f"Maia weights not found at {self.weights}.\n"
                "Weights are not committed; download them with:\n"
                "  uv run python research/scripts/fetch_maia.py"
            )
        super().__init__(
            [
                "lc0",
                f"--weights={self.weights}",
                f"--backend={backend}",
            ],
            options={
                "VerboseMoveStats": "true",
                "PolicyTemperature": "1.0",
            },
        )

    def policy(self, board: chess.Board) -> dict[chess.Move, float]:
        """Raw policy distribution over legal moves, summing to ~1.

        Evaluated at a single node, so this is the network's prior — its opinion
        about what a human of this rating plays — with no search on top.

        lc0 carries search state from one `position` to the next: on lc0 0.32.1 a
        prior moved by 0.46 depending on which positions the same process saw
        before it. `ucinewgame` before every position makes each answer equal a
        fresh process's, as the Stockfish wrapper already does for its searches.
        """
        self.send("ucinewgame")
        self.ready()
        self.send(f"position fen {board.fen()}")
        self.send("go nodes 1")
        lines = self.read_until("bestmove")

        distribution: dict[chess.Move, float] = {}
        for line in lines:
            match = _MOVE_STATS_RE.match(line)
            if match is None:
                continue
            uci, percent = match.group(1), float(match.group(2))
            if uci == "node":  # the summary line, not a move
                continue
            # lc0 writes castling as king-takes-rook (`e1h1`). `from_uci` keeps that
            # spelling, which python-chess accepts as legal but which never equals
            # the generated `e1g1`, so callers looking up a standard move would miss
            # castling entirely. `parse_uci` returns the board's own move object.
            try:
                move = board.parse_uci(uci)
            except ValueError:  # illegal or malformed
                continue
            if move:  # `parse_uci("0000")` returns the null move rather than raising
                distribution[move] = percent / 100.0

        total = sum(distribution.values())
        if total <= 0:
            return {}
        return {move: p / total for move, p in distribution.items()}


class MaiaPool:
    """Warm `MaiaEngine` per rating, loaded on first use.

    Nine networks held open at once is a few hundred MB of RSS — cheap next to
    reloading a network for every position.
    """

    def __init__(
        self, weights_dir: Path | str = DEFAULT_WEIGHTS_DIR, backend: str = "eigen"
    ) -> None:
        self.weights_dir = Path(weights_dir)
        self.backend = backend
        self._pool: EnginePool[int] = EnginePool(self._make)
        self._identities: set[str] = set()

    def _make(self, rating: int) -> MaiaEngine:
        return MaiaEngine(self.weights_dir / f"maia-{rating}.pb.gz", backend=self.backend)

    def engine(self, rating: int) -> MaiaEngine:
        if rating not in MAIA_RATINGS:
            raise ValueError(f"no Maia network for rating {rating}; have {MAIA_RATINGS}")
        engine = self._pool.get(rating)
        assert isinstance(engine, MaiaEngine)
        self._identities.add(engine.identity)
        return engine

    @property
    def identity(self) -> str | None:
        """lc0's UCI `id name` for every process this pool has run, or None if none.

        Recorded with each policy-producing run because the August 2026 runs never
        recorded which build produced them, and this machine's lc0 0.32.1 was
        installed on 2026-10-07, after them. Kept after `close()`, since scripts
        write their output once the pool is closed. Two builds in one run are
        joined rather than hidden.
        """
        live = {engine.identity for engine in self._pool._engines.values()}
        seen = sorted(self._identities | live)
        return "; ".join(seen) if seen else None

    def policy(self, board: chess.Board, rating: int) -> dict[chess.Move, float]:
        return self.engine(rating).policy(board)

    def close(self) -> None:
        self._pool.close()

    def __enter__(self) -> MaiaPool:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


def nearest_maia_rating(rating: int) -> int:
    """Closest available Maia network to `rating`, clamped to the shipped range."""
    return min(MAIA_RATINGS, key=lambda r: abs(r - rating))


def reply_distribution(
    board: chess.Board,
    self_elo: int,
    oppo_elo: int,
    top_k: int = 10,
    prob_floor: float = 0.02,
    pool: MaiaPool | None = None,
) -> dict[chess.Move, float]:
    """Top-k human reply distribution, floored and renormalised to sum to 1.

    `oppo_elo` is accepted for interface compatibility but unused: Maia conditions
    only on the player to move. Keeping it in the signature means callers do not
    have to change when a rating-difference-aware model arrives.

    The floor exists so that a move Maia considers unlikely is never treated as
    impossible — a swindle that only works against a 2%-probability blunder is
    still a real swindle, and dropping the tail would hide exactly those.
    """
    owned = pool is None
    pool = pool or MaiaPool()
    try:
        raw = pool.policy(board, nearest_maia_rating(self_elo))
    finally:
        if owned:
            pool.close()

    if not raw:
        return {}

    top = sorted(raw.items(), key=lambda kv: -kv[1])[:top_k]
    floored = {move: max(p, prob_floor) for move, p in top}
    total = sum(floored.values())
    return {move: p / total for move, p in floored.items()}
