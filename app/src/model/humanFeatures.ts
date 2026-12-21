import { Chess, SQUARES, type Color, type Move, type Square } from "chess.js";
import type { Candidate } from "../engine/stockfish";
import { MULTI_PV } from "../engine/uci";
import type { HistoryFeatures } from "./featuresV4";
import { humanContext, validPrediction } from "./predictionContext";
import { geometry } from "./forecastV5";

const piece = { p: 1, n: 2, b: 3, r: 4, q: 5, k: 6 };
const cost = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 15 };
const other = (side: Color) => side === "w" ? "b" : "w";
const file = (sq: Square) => sq.charCodeAt(0) - 97;
const rank = (sq: Square) => Number(sq[1]) - 1;
const index = (sq: Square) => 8 * rank(sq) + file(sq);
const distance = (a: Square, b: Square) =>
  Math.max(Math.abs(file(a) - file(b)), Math.abs(rank(a) - rank(b)));
const centre = (n: number) => Math.abs(2 * n - 7);
const clamp = (cp: number) => Math.max(-1000, Math.min(1000, cp));
const value = (cp: number) => 1 / (1 + Math.exp(-0.00368208 * clamp(cp)));
const gap = (a: number, b: number) => Math.min(200, Math.max(0, a - b));

/** Break ties like python-chess, by piece type then square in a1 to h8 order. */
function cheapest(board: Chess, squares: Square[]) {
  let key = Infinity;
  let source: Square | undefined;
  for (const sq of squares) {
    const order = 64 * piece[board.get(sq)!.type] + index(sq);
    if (order < key) {
      key = order;
      source = sq;
    }
  }
  return { source, worth: source ? cost[board.get(source)!.type] : 0 };
}

/** Consume a private board, removing each attacker to expose the next sliding piece. */
function exchanges(board: Chess, to: Square) {
  const involved: number[] = [];
  let side = board.turn();
  let worth = cost[board.get(to)!.type];
  for (let i = 0; i < 6; i++) {
    const attacker = cheapest(board, board.attackers(to, side));
    if (!attacker.source || (attacker.worth === cost.k && board.isAttacked(to, other(side)))) break;
    involved.push(worth);
    worth = attacker.worth;
    board.remove(attacker.source);
    side = other(side);
  }
  let net = 0;
  for (const v of involved.reverse()) net = Math.max(0, v - net);
  return net;
}

const diagonals = [[1, 1], [1, -1], [-1, 1], [-1, -1]];
const straight = [[1, 0], [-1, 0], [0, 1], [0, -1]];
const allDirections = [...diagonals, ...straight];
const knight = [
  [2, 1], [1, 2], [2, -1], [1, -2], [-2, 1], [-1, 2], [-2, -1], [-1, -2],
];
const pawn = { w: [[-1, 1], [1, 1]], b: [[-1, -1], [1, -1]] };
const directions = { n: knight, b: diagonals, r: straight, q: allDirections, k: allDirections };
const square = (f: number, r: number) => SQUARES[(7 - r) * 8 + f];

/** Walk only the moved piece's attacks. Include pinned attackers and defended pieces. */
function attacksFrom(board: Chess, from: Square) {
  const { type, color } = board.get(from)!;
  const rays = type === "p" ? pawn[color] : directions[type];
  const slides = type === "b" || type === "r" || type === "q";
  const squares: Square[] = [];
  for (const [dx, dy] of rays) {
    let f = file(from) + dx, r = rank(from) + dy;
    while (f >= 0 && f < 8 && r >= 0 && r < 8) {
      const sq = square(f, r);
      squares.push(sq);
      if (!slides || board.get(sq)) break;
      f += dx;
      r += dy;
    }
  }
  return squares;
}

function tactics(board: Chess, m: Move, king: Square, capture: number, check: boolean) {
  const { from, to, color: us } = m;
  const them = other(us);
  const attackers = board.attackers(from, them);
  const defenders = board.attackers(from, us);
  const threat = cheapest(board, attackers).worth;
  const start = us === "w" ? rank(from) : 7 - rank(from);
  const end = us === "w" ? rank(to) : 7 - rank(to);

  // Each alternative starts from the same position. Chess.js accounts for
  // the rook in castling, en passant removals and underpromotions.
  const after = new Chess(m.after);
  const gain = capture + (m.promotion ? cost[m.promotion] - 1 : 0);
  const defended = after.attackers(to, us);
  const attacked = after.attackers(to, them);
  const target = cheapest(after, attacked).worth;
  const options = check ? Math.min(5, after.moves().length) : 0;
  let threats = 0, highest = 0, hanging = 0, ring = 0;
  let friends = 0, newFriends = 0, others = 0;
  let ourPawns = 0, theirPawns = 0;
  if (m.piece === "p") {
    for (let r = 0; r < 8; r++) {
      const p = after.get(square(file(to), r));
      if (p?.type !== "p") continue;
      if (p.color === us) ourPawns++;
      else theirPawns++;
    }
  }
  const before = attacksFrom(board, from);
  for (const sq of attacksFrom(after, to)) {
    const p = after.get(sq);
    if (distance(sq, king) === 1) ring++;
    const fresh = !before.includes(sq);
    if (p?.color === us) {
      friends++;
      if (fresh) newFriends++;
    } else {
      others++;
      if (!fresh || !p || p.type === "k") continue;
      threats++;
      highest = Math.max(highest, cost[p.type]);
      if (!after.isAttacked(sq, them)) hanging = Math.max(hanging, cost[p.type]);
    }
  }
  const pawnDefence = defended.some((sq) => after.get(sq)!.type === "p");
  const pawnAttack = attacked.some((sq) => after.get(sq)!.type === "p");
  const loss = attacked.length ? exchanges(after, to) : 0;
  return [
    Math.log1p(attackers.length), Math.log1p(defenders.length), threat,
    Number(threat > 0 && (!defenders.length || threat < cost[m.piece])),
    Math.log1p(attacked.length), Math.log1p(defended.length), target,
    Number(pawnDefence), Number(pawnAttack), loss, gain - loss,
    Number(gain < loss), Number(gain === loss && gain > 0), Number(gain > loss),
    Number(check && !options), options, threats, highest, hanging, ring,
    friends, newFriends, others, distance(from, king) - distance(to, king),
    Number(m.piece === "p" && !theirPawns), Number(m.piece === "p" && ourPawns > 1),
    Number(start === 0 && (m.piece === "n" || m.piece === "b")),
    start, end, centre(file(from)), centre(file(to)), Math.abs(file(from) - file(to)),
    Number(to[0] === from[0]), Number(to[1] === from[1]),
  ];
}

/** Without counts, compute only the position and losses needed by an external policy. */
export function humanFeatures(
  fen: string,
  h: HistoryFeatures,
  candidates: readonly Candidate[],
  counts?: readonly number[],
) {
  if (!validPrediction(h, candidates)) return;
  const history = humanContext(h);
  let board: Chess;
  try {
    board = new Chess(fen);
  } catch {
    return;
  }
  const legal = board.moves({ verbose: true });
  if (candidates.length !== Math.min(MULTI_PV, legal.length)) return;
  const moves: Move[] = [];
  for (const c of candidates) {
    const move = legal.find((m) => m.lan === c.uci);
    if (!move) return;
    moves.push(move);
  }
  const us = board.turn();
  const them = other(us);
  const best = Math.max(...candidates.map((c) => c.evalCp));
  const losses = candidates.map((c) => value(best) - value(c.evalCp));
  const safe = losses.filter((v) => v <= 0.05).length;
  const checks = moves.map((m) => /[+#]$/.test(m.san));
  const captures = moves.map((m) => m.captured ? cost[m.captured] : 0);
  const context = {
    ...geometry(fen),
    ...history,
    best: clamp(best),
    legal: legal.length,
    in_check: Number(board.inCheck()),
    safe_count: safe,
    safe_fraction: safe / moves.length,
    second_drop: losses[1],
    fifth_drop: losses[Math.min(4, moves.length - 1)],
    giving_check: checks.filter(Boolean).length,
    can_capture: captures.filter(Boolean).length,
    queen_on_board: Number(fen.split(" ")[0].toLowerCase().includes("q")),
    best_check: Number(checks[0]),
    best_capture: captures[0],
    best_threatened: Number(board.isAttacked(moves[0].from, them)),
  };
  const san = moves.map((m) => m.san);
  if (!counts) return { rows: [], context, losses, san };
  const king = board.findPiece({ type: "k", color: them })[0];
  if (!king) return;
  const flip = us === "w" ? 0 : 56;
  const origins = moves.map((m) => m.from);
  const destinations = moves.map((m) => m.to);
  // Keep the 88 inputs in the order used by swindlefish.winprob.policy_v61.inputs.
  const rows = moves.map((m, i) => {
    const { from, to } = m;
    const danger = board.isAttacked(to, them);
    const threatened = board.isAttacked(from, them);
    const defended = board.attackers(to, us).some((sq) => sq !== from);
    const cp = candidates[i].evalCp;
    const cpLoss = Math.min(2000, best - cp);
    const key = 64 * (index(from) ^ flip) + (index(to) ^ flip);
    return [
      piece[m.piece], captures[i], Number(m.isKingsideCastle() || m.isQueensideCastle()),
      Number(checks[i]), Number(!!m.promotion), Number(threatened), Number(defended),
      Number(danger), Number(threatened && !danger), distance(from, to), distance(to, king),
      us === "w" ? rank(to) - rank(from) : rank(from) - rank(to), centre(file(to)) + centre(rank(to)),
      i + 1, losses[i], cpLoss, context.best, h.ply, legal.length, h.stm_rating,
      context.in_check, context.second_drop,
      ...[1, 2, 3, 4, 5, 6].map((p) => Number(piece[m.piece] === p)),
      Number(captures[i] > 0), Math.log1p(cpLoss / 25), Math.log1p(i), Number(i === 0),
      Number(cpLoss < 30), Number(losses[i] <= 0.05),
      ...tactics(board, m, king, captures[i], checks[i]),
      Math.log1p(h.stm_clock), Math.log1p(h.base_seconds + 40 * h.increment),
      h.stm_rating - h.opp_rating, h.increment, Number(h.stm_clock <= 10),
      moves.length, context.safe_fraction, context.queen_on_board, Math.log1p(counts[key]),
      origins.filter((s) => s === from).length, destinations.filter((s) => s === to).length,
      Number(from === origins[0]), Number(to === destinations[0]),
      Number(i === origins.indexOf(from)), Number(i === destinations.indexOf(to)),
      gap(cp, candidates[i + 1]?.evalCp ?? cp), gap(candidates[i - 1]?.evalCp ?? cp, cp),
      context.giving_check, context.can_capture, context.fifth_drop,
    ].map(Math.fround);
  });
  return { rows, context, losses, san };
}
