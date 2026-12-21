"""Pre-move difficulty features for the app's 20-line search and a Maia teacher."""

from __future__ import annotations

import math

import chess

from swindlefish.winprob.v5 import GEOMETRY, PIECE_VALUES, geometry

BASE = ("stm_rating", "stm_clock", "increment", "base_seconds", "best")
NARROW = BASE + ("safe_count", "safe_fraction", "legal", "second_drop", "fifth_drop")
DETAIL = NARROW + (
    "ply",
    "opp_clock",
    "opp_rating",
    "giving_check",
    "can_capture",
    "in_check",
    "best_capture",
    "best_check",
    "best_threatened",
    "queen_on_board",
    *GEOMETRY,
)
MASS = ("safe_mass", "top_mass", "entropy", "expected_drop", "likely_safe")
CHOICE = (
    "piece",
    "capture",
    "castle",
    "check",
    "promotion",
    "threatened",
    "defended",
    "danger",
    "escape",
    "distance",
    "king_distance",
    "advance",
    "centrality",
    "rank",
    "loss",
    "cp_loss",
    "best",
    "ply",
    "legal",
    "stm_rating",
    "in_check",
    "second_drop",
)


def value(cp):
    return 1 / (1 + math.exp(-0.00368208 * max(-1000, min(1000, cp))))


def features(fen, moves, context):
    """Context has only ratings, clocks and ply. No played move is needed."""
    b = chess.Board(fen)
    legal = b.legal_moves.count()
    if len(moves) != min(20, legal) or legal < 2 or len({m for m, _ in moves}) != len(moves):
        raise ValueError("Need complete, distinct principal variations")
    best = max(v for _, v in moves)
    drops = [value(best) - value(v) for _, v in moves]
    safe = sum(d <= 0.05 for d in drops)
    pos = {
        k: context[k]
        for k in (
            "stm_rating",
            "opp_rating",
            "stm_clock",
            "opp_clock",
            "base_seconds",
            "increment",
            "ply",
        )
    }
    pos.update(dict(zip(GEOMETRY, geometry(b), strict=True)))
    pos.update(
        best=max(-1000, min(1000, best)),
        legal=legal,
        safe_count=safe,
        safe_fraction=safe / len(moves),
        second_drop=drops[1],
        fifth_drop=drops[min(len(moves) - 1, 4)],
        in_check=int(b.is_check()),
        queen_on_board=int(bool(b.queens)),
    )
    choices = []
    for j, (uci, cp) in enumerate(moves):
        m = b.parse_uci(uci)
        fr, to = m.from_square, m.to_square
        threat = int(b.is_attacked_by(not b.turn, fr))
        danger = int(b.is_attacked_by(not b.turn, to))
        victim = b.piece_type_at(to) or int(b.is_en_passant(m))
        choices.append(
            dict(
                piece=b.piece_type_at(fr),
                capture=PIECE_VALUES[victim],
                castle=int(b.is_castling(m)),
                check=int(b.gives_check(m)),
                promotion=int(bool(m.promotion)),
                threatened=threat,
                defended=int(bool(b.attackers_mask(b.turn, to) & ~chess.BB_SQUARES[fr])),
                danger=danger,
                escape=threat * (1 - danger),
                distance=chess.square_distance(fr, to),
                king_distance=chess.square_distance(to, b.king(not b.turn)),
                advance=(to // 8 - fr // 8) * (1 if b.turn else -1),
                centrality=abs(2 * (to % 8) - 7) + abs(2 * (to // 8) - 7),
                rank=j + 1,
                loss=drops[j],
                cp_loss=min(2000, best - cp),
                **{
                    k: pos[k]
                    for k in ("best", "ply", "legal", "stm_rating", "in_check", "second_drop")
                },
            )
        )
    pos.update(
        giving_check=sum(c["check"] for c in choices),
        can_capture=sum(c["capture"] > 0 for c in choices),
        best_capture=choices[0]["capture"],
        best_check=choices[0]["check"],
        best_threatened=choices[0]["threatened"],
    )
    return pos, choices


def summary(loss, prob):
    """Normalize within searched moves. Tail moves have no estimated score."""
    total = sum(prob)
    if total <= 0:
        raise ValueError("No move probability")
    weights = [p / total for p in prob]
    return dict(
        safe_mass=sum(w for w, d in zip(weights, loss, strict=True) if d <= 0.05),
        top_mass=weights[0],
        entropy=-sum(w * math.log(w) for w in weights if w > 0),
        expected_drop=sum(w * d for w, d in zip(weights, loss, strict=True)),
        likely_safe=int(loss[weights.index(max(weights))] <= 0.05),
    )
