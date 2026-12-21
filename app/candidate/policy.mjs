// Maia-3 5M, one position at a time. Each board faces its own side to move.
function square(name, black) {
  const index = name.charCodeAt(0) - 97 + 8 * (Number(name[1]) - 1);
  return black ? index ^ 56 : index;
}

export function tokens(Chess, history) {
  if (!history.length || history.length > 8) throw new RangeError("Invalid history length");
  const boards = history.map((fen) => new Chess(fen));
  const data = new Float32Array(64 * 96);
  for (let t = 0; t < 8; ++t) {
    const board = boards[Math.max(0, t + boards.length - 8)];
    for (const rank of board.board()) {
      for (const p of rank) {
        if (!p) continue;
        const sq = square(p.square, board.turn() === "b");
        const channel = (p.color === board.turn() ? 0 : 6) + "pnbrqk".indexOf(p.type);
        data[96 * sq + 12 * t + channel] = 1;
      }
    }
  }
  return { data, board: boards.at(-1) };
}

export function indexOfMove({ from, to, promotion, color }) {
  const a = square(from, color === "b");
  const b = square(to, color === "b");
  return promotion
    ? 4096 + 4 * (8 * (a % 8) + b % 8) + "qrbn".indexOf(promotion)
    : a * 64 + b;
}

export async function policy3(ort, session, Chess, { history, stm, opp }) {
  const { data, board } = tokens(Chess, history);
  const { logits } = await session.run({
    boards: new ort.Tensor("float32", data, [1, 64, 96]),
    ratings: new ort.Tensor("float32", Float32Array.of(stm, opp), [2]),
  });
  const moves = board.moves({ verbose: true });
  const scores = moves.map((m) => logits.data[indexOfMove(m)]);
  const best = Math.max(...scores);
  const weights = scores.map((s) => Math.exp(s - best));
  const total = weights.reduce((a, b) => a + b, 0);
  if (!(total > 0)) throw new RangeError("Invalid Maia-3 probabilities");
  return Object.fromEntries(moves.map((m, i) => [m.from + m.to + (m.promotion ?? ""), weights[i] / total]));
}
