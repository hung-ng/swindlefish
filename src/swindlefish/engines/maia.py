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
import subprocess
from pathlib import Path
from types import TracebackType

import chess

# Maia ships these ratings and no others. The gaps at both ends matter: a shifted
# rating outside this range cannot be modelled, which is the censoring Phase 4 has
# to work around rather than silently clamp.
MAIA_RATINGS = (1100, 1200, 1300, 1400, 1500, 1600, 1700, 1800, 1900)

DEFAULT_WEIGHTS_DIR = Path("engines/weights")

# lc0's VerboseMoveStats lines look like:
#   info string e2e4  (322 ) N: 0 (+ 0) (P: 50.22%) (WL: ...) ...
# The move and its prior P are the only fields needed.
_MOVE_STATS_RE = re.compile(r"^info string\s+(\S+)\s+\(\s*\d+\s*\)\s+N:.*?\(P:\s*([\d.]+)%\)")


class MaiaEngine:
    """A single warm lc0 process pinned to one Maia network."""

    def __init__(self, weights: Path | str, backend: str = "eigen") -> None:
        self.weights = Path(weights)
        if not self.weights.exists():
            raise FileNotFoundError(
                f"Maia weights not found at {self.weights}.\n"
                "Weights are not committed; download them with:\n"
                "  uv run python scripts/fetch_maia.py"
            )
        self._process = subprocess.Popen(
            [
                "lc0",
                f"--weights={self.weights}",
                f"--backend={backend}",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )
        self._send("uci")
        self._read_until("uciok")
        # Policy priors are only printed with VerboseMoveStats on.
        self._send("setoption name VerboseMoveStats value true")
        # Maia is trained to predict moves at temperature 1; lc0's default
        # PolicyTemperature is tuned for search and would distort the
        # distribution we are reading.
        self._send("setoption name PolicyTemperature value 1.0")
        self._ready()

    def _send(self, command: str) -> None:
        assert self._process.stdin is not None
        self._process.stdin.write(command + "\n")
        self._process.stdin.flush()

    def _read_until(self, token: str) -> list[str]:
        assert self._process.stdout is not None
        lines: list[str] = []
        while True:
            line = self._process.stdout.readline()
            if not line:
                raise RuntimeError(f"lc0 closed the stream while waiting for {token!r}")
            lines.append(line.rstrip())
            if line.startswith(token):
                return lines

    def _ready(self) -> None:
        self._send("isready")
        self._read_until("readyok")

    def policy(self, board: chess.Board) -> dict[chess.Move, float]:
        """Raw policy distribution over legal moves, summing to ~1.

        Evaluated at a single node, so this is the network's prior — its opinion
        about what a human of this rating plays — with no search on top.
        """
        self._send(f"position fen {board.fen()}")
        self._send("go nodes 1")
        lines = self._read_until("bestmove")

        distribution: dict[chess.Move, float] = {}
        for line in lines:
            match = _MOVE_STATS_RE.match(line)
            if match is None:
                continue
            uci, percent = match.group(1), float(match.group(2))
            if uci == "node":  # the summary line, not a move
                continue
            try:
                move = chess.Move.from_uci(uci)
            except ValueError:
                continue
            if move in board.legal_moves:
                distribution[move] = percent / 100.0

        total = sum(distribution.values())
        if total <= 0:
            return {}
        return {move: p / total for move, p in distribution.items()}

    def close(self) -> None:
        if self._process.poll() is None:
            try:
                self._send("quit")
                self._process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                self._process.kill()

    def __enter__(self) -> MaiaEngine:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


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
        self._engines: dict[int, MaiaEngine] = {}

    def engine(self, rating: int) -> MaiaEngine:
        if rating not in MAIA_RATINGS:
            raise ValueError(f"no Maia network for rating {rating}; have {MAIA_RATINGS}")
        if rating not in self._engines:
            self._engines[rating] = MaiaEngine(
                self.weights_dir / f"maia-{rating}.pb.gz", backend=self.backend
            )
        return self._engines[rating]

    def policy(self, board: chess.Board, rating: int) -> dict[chess.Move, float]:
        return self.engine(rating).policy(board)

    def close(self) -> None:
        for engine in self._engines.values():
            engine.close()
        self._engines.clear()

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
