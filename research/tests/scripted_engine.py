"""Stockfish stand-in for move scoring and opponent replies."""

from swindlefish.engines.stockfish import Score


class ScriptedEngine:
    def __init__(self, *, scores=None, candidates=None, default=0):
        self.scores = scores or {}
        self.scripted_candidates = candidates
        self.default = default
        self.evaluated_fens = []
        self.candidate_calls = 0
        # Per-FEN best move, used at depth 2 for our own follow-up at a leaf.
        self.follow_ups = {}

    def evaluate(self, board, depth=12):
        del depth
        fen = board.fen()
        self.evaluated_fens.append(fen)
        return Score.from_cp(self.scores.get(fen, self.default))

    def candidates(self, board, multipv=5, depth=12):
        del depth
        self.candidate_calls += 1
        fen = board.fen()
        scripted = self.follow_ups.get(fen)
        if scripted is not None:
            return [(scripted, Score.from_cp(self.scores.get(fen, self.default)))]
        if self.scripted_candidates is not None:
            return self.scripted_candidates[:multipv]
        return [(move, Score.from_cp(self.default)) for move in list(board.legal_moves)[:multipv]]
