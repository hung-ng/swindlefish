"""Stockfish evaluation and multi-PV candidate generation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

import chess

from swindlefish.cache import EvalCache, canonical_params
from swindlefish.data.schema import MATE_CP
from swindlefish.engines.base import UCIEngine

DEFAULT_DEPTH = 12
DEFAULT_MULTIPV = 5
ENGINE_NAME = "stockfish-18"

_INFO_RE = re.compile(
    r"\bmultipv (?P<multipv>\d+).*?"
    r"\bscore (?:cp (?P<cp>-?\d+)|mate (?P<mate>-?\d+)).*?"
    r"\bpv (?P<pv>\S+)"
)


@dataclass(frozen=True, slots=True)
class Score:
    """An engine evaluation from the root side-to-move point of view."""

    cp: int | None = None
    mate: int | None = None

    def __post_init__(self) -> None:
        if (self.cp is None) == (self.mate is None):
            raise ValueError("exactly one of cp or mate must be set")

    @classmethod
    def from_cp(cls, centipawns: int) -> Score:
        return cls(cp=centipawns)

    @classmethod
    def from_mate(cls, moves: int) -> Score:
        return cls(mate=moves)

    @property
    def scalar(self) -> int:
        if self.cp is not None:
            return self.cp
        assert self.mate is not None
        return MATE_CP if self.mate > 0 else -MATE_CP

    def negate(self) -> Score:
        if self.cp is not None:
            return Score.from_cp(-self.cp)
        assert self.mate is not None
        return Score.from_mate(-self.mate)


def parse_info_line(line: str) -> tuple[int, Score, chess.Move] | None:
    """Return ``(multipv index, score, first PV move)`` from an info line."""
    match = _INFO_RE.search(line)
    if match is None:
        return None
    try:
        move = chess.Move.from_uci(match.group("pv"))
    except ValueError:
        return None
    if match.group("cp") is not None:
        score = Score.from_cp(int(match.group("cp")))
    else:
        score = Score.from_mate(int(match.group("mate")))
    return int(match.group("multipv")), score, move


class StockfishEngine(UCIEngine):
    """One warm Stockfish process backed by an optional persistent cache."""

    def __init__(self, command: str = "stockfish", cache: EvalCache | None = None) -> None:
        super().__init__([command])
        self.cache = cache

    def _search(
        self,
        board: chess.Board,
        multipv: int,
        depth: int,
    ) -> list[tuple[chess.Move, Score]]:
        params = canonical_params(depth=depth, multipv=multipv, op="search")
        if self.cache is not None:
            cached = self.cache.get(board.fen(), ENGINE_NAME, params)
            if cached is not None:
                return _decode_results(cached)

        for attempt in range(2):
            try:
                results = self._run_search(board, multipv, depth)
                break
            except (OSError, RuntimeError, TimeoutError):
                if attempt == 1:
                    raise
                self.restart()

        if self.cache is not None:
            self.cache.put(board.fen(), ENGINE_NAME, params, _encode_results(results))
        return results

    def _run_search(
        self,
        board: chess.Board,
        multipv: int,
        depth: int,
    ) -> list[tuple[chess.Move, Score]]:
        """Perform one UCI search; retry policy lives in ``_search``."""
        self.set_option("MultiPV", str(multipv))
        self.ready()
        self.send(f"position fen {board.fen()}")
        self.send(f"go depth {depth}")
        lines = self.read_until("bestmove")

        best: dict[int, tuple[chess.Move, Score]] = {}
        for line in lines:
            parsed = parse_info_line(line)
            if parsed is None:
                continue
            index, score, move = parsed
            best[index] = (move, score)
        return [best[index] for index in sorted(best)]

    def evaluate(self, board: chess.Board, depth: int = DEFAULT_DEPTH) -> Score:
        """Evaluate ``board`` from its side-to-move point of view."""
        if board.is_game_over():
            outcome = board.outcome()
            if outcome is None or outcome.winner is None:
                return Score.from_cp(0)
            return Score.from_mate(1 if outcome.winner == board.turn else -1)

        results = self._search(board, multipv=1, depth=depth)
        return results[0][1] if results else Score.from_cp(0)

    def candidates(
        self,
        board: chess.Board,
        multipv: int = DEFAULT_MULTIPV,
        depth: int = DEFAULT_DEPTH,
    ) -> list[tuple[chess.Move, Score]]:
        """Return the engine's top moves in engine-ranked order."""
        legal_count = board.legal_moves.count()
        if legal_count == 0:
            return []
        return self._search(board, multipv=min(multipv, legal_count), depth=depth)


def _encode_results(results: list[tuple[chess.Move, Score]]) -> bytes:
    rows = [
        {
            "move": move.uci(),
            "cp": score.cp,
            "mate": score.mate,
        }
        for move, score in results
    ]
    return json.dumps(rows, separators=(",", ":")).encode()


def _decode_results(payload: bytes) -> list[tuple[chess.Move, Score]]:
    rows = json.loads(payload)
    return [
        (
            chess.Move.from_uci(row["move"]),
            Score(cp=row["cp"], mate=row["mate"]),
        )
        for row in rows
    ]
