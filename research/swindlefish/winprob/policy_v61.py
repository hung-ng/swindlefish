"""Offline human move probabilities over a pre-move Stockfish candidate list."""

from __future__ import annotations

import json
import math
from pathlib import Path

import chess
import numpy as np

from swindlefish.winprob.mistake import CHOICE, features

WEIGHTS = Path(__file__).with_suffix(".json")


def prior_key(uci, white):
    src = (ord(uci[0]) - 97) + 8 * (ord(uci[1]) - 49)
    dst = (ord(uci[2]) - 97) + 8 * (ord(uci[3]) - 49)
    flip = 0 if white else 56
    return 64 * (src ^ flip) + (dst ^ flip)


WORTH = (0, 1, 3, 3, 5, 9, 15)


def cheapest(b, mask):
    for i, bits in enumerate((b.pawns, b.knights, b.bishops, b.rooks, b.queens, b.kings), 1):
        if piece := bits & mask:
            return WORTH[i], piece & -piece
    return 0, 0


def exchanges(b, dst):
    """Estimate what a series of cheapest recaptures on this square costs the mover."""
    occupied = b.occupied
    turn = b.turn
    involved = []
    cost = WORTH[b.piece_type_at(dst)]
    for _ in range(6):
        pieces = b.attackers_mask(turn, dst, occupied) & occupied
        if not pieces:
            break
        attacker, src = cheapest(b, pieces)
        if attacker == 15 and b.attackers_mask(not turn, dst, occupied) & occupied:
            break
        involved.append(cost)
        cost = attacker
        occupied ^= src
        turn = not turn
    net = 0
    for v in reversed(involved):
        net = max(0, v - net)
    return net


def tactics(b, uci, choice):
    move = chess.Move.from_uci(uci)
    fr, to = move.from_square, move.to_square
    us = b.turn
    before = b.attacks_mask(fr)
    enemy_king = b.king(not us)
    attacker = b.attackers_mask(not us, fr)
    defenders = b.attackers_mask(us, fr)
    threat = cheapest(b, attacker)[0]
    pawn = choice["piece"] == 1
    start = chess.square_rank(fr) if us else 7 - chess.square_rank(fr)
    end = chess.square_rank(to) if us else 7 - chess.square_rank(to)
    old_ring = chess.BB_KING_ATTACKS[enemy_king]
    b.push(move)
    gain = choice["capture"] + (WORTH[move.promotion] - 1 if move.promotion else 0)
    defenders_new = b.attackers_mask(us, to)
    attacked = b.attackers_mask(not us, to)
    loss = exchanges(b, to) if attacked else 0
    target = cheapest(b, attacked)[0]
    new_attacks = b.attacks_mask(to)
    new_threats = (new_attacks & ~before) & b.occupied_co[not us] & ~b.kings
    hanging = highest = 0
    for sq in chess.scan_forward(new_threats):
        v = WORTH[b.piece_type_at(sq)]
        highest = max(highest, v)
        if not b.attackers_mask(not us, sq):
            hanging = max(hanging, v)
    options = 0
    if choice["check"]:
        options = min(5, b.legal_moves.count())
    extras = [
        math.log1p(attacker.bit_count()),
        math.log1p(defenders.bit_count()),
        threat,
        bool(threat and (not defenders or threat < WORTH[choice["piece"]])),
        math.log1p(attacked.bit_count()),
        math.log1p(defenders_new.bit_count()),
        target,
        bool(defenders_new & b.pawns),
        bool(attacked & b.pawns),
        loss,
        gain - loss,
        int(gain < loss),
        int(gain == loss and gain > 0),
        int(gain > loss),
        int(bool(choice["check"]) and not options),
        options,
        new_threats.bit_count(),
        highest,
        hanging,
        (new_attacks & old_ring).bit_count(),
        (new_attacks & b.occupied_co[us]).bit_count(),
        (new_attacks & ~before & b.occupied_co[us]).bit_count(),
        (new_attacks & ~b.occupied_co[us]).bit_count(),
        chess.square_distance(fr, enemy_king) - chess.square_distance(to, enemy_king),
        bool(pawn and not (chess.BB_FILES[to % 8] & b.pawns & b.occupied_co[not us])),
        bool(pawn and (chess.BB_FILES[to % 8] & b.pawns & b.occupied_co[us]).bit_count() > 1),
        int(start == 0 and choice["piece"] in (2, 3)),
        start,
        end,
        abs(2 * (fr % 8) - 7),
        abs(2 * (to % 8) - 7),
        abs(fr % 8 - to % 8),
        int(to % 8 == fr % 8),
        int(fr // 8 == to // 8),
    ]
    b.pop()
    return extras


def inputs(row, counts):
    """Only pre-move fields and the candidate search enter the model."""
    pos, moves = features(row["fen"], row["moves"], row)
    b = chess.Board(row["fen"])
    left = math.log1p(row["stm_clock"])
    ratings = row["stm_rating"] - row["opp_rating"]
    pace = math.log1p(row["base_seconds"] + 40 * row["increment"])
    origins = [u[:2] for u, _ in row["moves"]]
    targets = [u[2:4] for u, _ in row["moves"]]
    raw = []
    for i, (choice, (uci, cp)) in enumerate(zip(moves, row["moves"], strict=True)):
        extra = tactics(b, uci, choice)
        raw.append(
            [
                *(choice[k] for k in CHOICE),
                *[choice["piece"] == j for j in range(1, 7)],
                choice["capture"] > 0,
                math.log1p(choice["cp_loss"] / 25),
                math.log1p(i),
                i == 0,
                choice["cp_loss"] < 30,
                choice["loss"] <= 0.05,
                *extra,
                left,
                pace,
                ratings,
                row["increment"],
                row["stm_clock"] <= 10,
                len(moves),
                pos["safe_fraction"],
                pos["queen_on_board"],
                math.log1p(counts[prior_key(uci, b.turn)]),
                origins.count(uci[:2]),
                targets.count(uci[2:4]),
                int(uci[:2] == origins[0]),
                int(uci[2:4] == targets[0]),
                int(i == origins.index(uci[:2])),
                int(i == targets.index(uci[2:4])),
                min(200, max(0, cp - row["moves"][min(i + 1, len(moves) - 1)][1])),
                min(200, max(0, row["moves"][max(0, i - 1)][1] - cp)),
                pos["giving_check"],
                pos["can_capture"],
                pos["fifth_drop"],
            ]
        )
    return np.asarray(raw, dtype=np.float32)


# The teacher-free prior uses only geometry. No score or rank enters the auxiliary task.
BLIND_COLUMNS = [*range(13), *range(17, 21), *range(22, 29), *range(34, 73), 75]


def normalize(z, mask):
    z = np.where(mask, z, -np.inf)
    p = np.exp(z - z.max(axis=-1, keepdims=True))
    return p / p.sum(axis=-1, keepdims=True)


def standardize(x, model):
    return np.clip((x[..., : len(model["mean"])] - model["mean"]) / model["std"], -5, 5)


def utility(model, x):
    a = standardize(x, model)
    return np.tanh(a @ model["w"] + model["b"]) @ model["v"]


def with_prior(x, prior):
    scores = utility(prior, x[..., BLIND_COLUMNS])
    return np.concatenate([x, scores[..., None]], axis=-1)


def predict(model, x, valid):
    if "prior" in model:
        x = with_prior(x, model["prior"])
    return normalize(utility(model, x), valid)


def load_policy(path=WEIGHTS):
    raw = json.loads(Path(path).read_text())
    for part in [raw, raw.get("prior", {})]:
        if part:
            for k in ("w", "b", "v", "mean", "std"):
                part[k] = np.asarray(part[k], dtype=np.float32)
    return raw


def move_weights(policy, row):
    """Probabilities in row['moves'] order, conditional on this candidate set."""
    x = inputs(row, policy["counts"])
    return predict(policy, x, np.ones(len(x), bool))
