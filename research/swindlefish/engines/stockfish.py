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
# The engine every recorded result was produced under (ADRs 001–021, August 2026).
# Narrowness checkpoints still pin to it; the eval cache keys by the running binary's
# own identity instead, through `StockfishEngine.cache_engine`.
ENGINE_NAME = "stockfish-18"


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


@dataclass(frozen=True, slots=True)
class PVLine:
    """One ranked root move with every move Stockfish reported in its PV."""

    move: chess.Move
    score: Score
    pv: tuple[chess.Move, ...]


def parse_pv_info_line(line: str) -> tuple[int, Score, tuple[chess.Move, ...]] | None:
    """Return a MultiPV index, score, and complete principal variation."""
    head, separator, pv_text = line.partition(" pv ")
    if not separator:
        return None
    multipv = re.search(r"\bmultipv (\d+)", head)
    cp = re.search(r"\bscore cp (-?\d+)", head)
    mate = re.search(r"\bscore mate (-?\d+)", head)
    if multipv is None or (cp is None and mate is None):
        return None
    try:
        pv = tuple(chess.Move.from_uci(token) for token in pv_text.split())
    except ValueError:
        return None
    if not pv:
        return None
    score = Score.from_cp(int(cp.group(1))) if cp else Score.from_mate(int(mate.group(1)))
    return int(multipv.group(1)), score, pv


def parse_info_line(line: str) -> tuple[int, Score, chess.Move] | None:
    """Return ``(multipv index, score, first PV move)`` from an info line."""
    parsed = parse_pv_info_line(line)
    if parsed is None:
        return None
    index, score, pv = parsed
    return index, score, pv[0]


class StockfishEngine(UCIEngine):
    """One warm Stockfish process backed by an optional persistent cache."""

    def __init__(self, command: str = "stockfish", cache: EvalCache | None = None) -> None:
        super().__init__([command])
        self.cache = cache

    @property
    def cache_engine(self) -> str:
        """Cache key for this binary, from its UCI `id name`.

        `Stockfish 18` maps to `stockfish-18`, the key every existing cache row was
        written under, so an upgraded binary misses rather than reading another
        version's results.
        """
        return "-".join(self.identity.lower().split())

    def _search(
        self,
        board: chess.Board,
        multipv: int,
        depth: int,
    ) -> list[tuple[chess.Move, Score]]:
        params = canonical_params(depth=depth, multipv=multipv, op="search-reset-v1")
        if self.cache is not None:
            cached = self.cache.get(board.fen(), self.cache_engine, params)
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
            self.cache.put(board.fen(), self.cache_engine, params, _encode_results(results))
        return results

    def _run_search(
        self,
        board: chess.Board,
        multipv: int,
        depth: int,
    ) -> list[tuple[chess.Move, Score]]:
        """Perform one UCI search; retry policy lives in ``_search``."""
        self.set_option("MultiPV", str(multipv))
        self.send("ucinewgame")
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

    def _search_pv(
        self,
        board: chess.Board,
        multipv: int,
        depth: int,
    ) -> list[PVLine]:
        params = canonical_params(
            depth=depth,
            multipv=multipv,
            op="candidate-lines-reset-v1",
        )
        if self.cache is not None:
            cached = self.cache.get(board.fen(), self.cache_engine, params)
            if cached is not None:
                return _decode_pv_lines(cached)

        for attempt in range(2):
            try:
                results = self._run_pv_search(board, multipv, depth)
                break
            except (OSError, RuntimeError, TimeoutError):
                if attempt == 1:
                    raise
                self.restart()

        if self.cache is not None:
            self.cache.put(board.fen(), self.cache_engine, params, _encode_pv_lines(results))
        return results

    def _run_pv_search(
        self,
        board: chess.Board,
        multipv: int,
        depth: int,
        searchmove: chess.Move | None = None,
    ) -> list[PVLine]:
        """Perform an unrestricted or searchmoves UCI search with complete PVs."""
        self.set_option("MultiPV", str(multipv))
        self.send("ucinewgame")
        self.ready()
        self.send(f"position fen {board.fen()}")
        command = f"go depth {depth}"
        if searchmove is not None:
            command += f" searchmoves {searchmove.uci()}"
        self.send(command)
        lines = self.read_until("bestmove")

        best: dict[int, PVLine] = {}
        for line in lines:
            parsed = parse_pv_info_line(line)
            if parsed is None:
                continue
            index, score, pv = parsed
            best[index] = PVLine(move=pv[0], score=score, pv=pv)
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
        return [
            (line.move, line.score)
            for line in self.candidate_lines(board, multipv=multipv, depth=depth)
        ]

    def candidate_lines(
        self,
        board: chess.Board,
        multipv: int = DEFAULT_MULTIPV,
        depth: int = DEFAULT_DEPTH,
    ) -> list[PVLine]:
        """Return engine-ranked root moves with their complete PVs."""
        legal_count = board.legal_moves.count()
        if legal_count == 0:
            return []
        return self._search_pv(board, multipv=min(multipv, legal_count), depth=depth)

    def principal_variation(
        self,
        board: chess.Board,
        move: chess.Move,
        depth: int = DEFAULT_DEPTH,
    ) -> PVLine | None:
        """Search one specified legal root move and preserve its accepted reply."""
        if move not in board.legal_moves:
            raise ValueError(f"illegal search move {move.uci()} for {board.fen()}")
        params = canonical_params(
            depth=depth,
            multipv=1,
            move=move.uci(),
            op="searchmove-pv-reset-v1",
        )
        if self.cache is not None:
            cached = self.cache.get(board.fen(), self.cache_engine, params)
            if cached is not None:
                lines = _decode_pv_lines(cached)
                return lines[0] if lines else None

        for attempt in range(2):
            try:
                lines = self._run_pv_search(board, 1, depth, searchmove=move)
                break
            except (OSError, RuntimeError, TimeoutError):
                if attempt == 1:
                    raise
                self.restart()

        if self.cache is not None:
            self.cache.put(board.fen(), self.cache_engine, params, _encode_pv_lines(lines))
        return lines[0] if lines else None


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


def _encode_pv_lines(lines: list[PVLine]) -> bytes:
    rows = [
        {
            "move": line.move.uci(),
            "cp": line.score.cp,
            "mate": line.score.mate,
            "pv": [move.uci() for move in line.pv],
        }
        for line in lines
    ]
    return json.dumps(rows, separators=(",", ":")).encode()


def _decode_pv_lines(payload: bytes) -> list[PVLine]:
    rows = json.loads(payload)
    return [
        PVLine(
            move=chess.Move.from_uci(row["move"]),
            score=Score(cp=row["cp"], mate=row["mate"]),
            pv=tuple(chess.Move.from_uci(move) for move in row["pv"]),
        )
        for row in rows
    ]
