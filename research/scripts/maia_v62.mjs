// Lc0 v0.32.1, INPUT_CLASSICAL_112_PLANE and a single "position fen" command.
// The Maia networks here use the 1858 logits from lc0 leela2onnx.
const start = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR";
const bands = Array.from({ length: 9 }, (_, i) => 1100 + i * 100);

export function nearestBand(elo) {
  if (!Number.isFinite(elo)) throw new Error("Missing rating");
  return bands.reduce((a, b) => Math.abs(elo - b) < Math.abs(elo - a) ? b : a);
}

function square(name, black) {
  const index = name.charCodeAt(0) - 97 + 8 * (Number(name[1]) - 1);
  return black ? index ^ 56 : index;
}

export function planes(board) {
  const [placement, side, rights, ep, halfmoves] = board.fen().split(" ");
  const black = side === "b";
  const data = new Float32Array(112 * 64);
  for (const rank of board.board()) {
    for (const piece of rank) {
      if (!piece) continue;
      const channel = (side === piece.color ? 0 : 6) + "pnbrqk".indexOf(piece.type);
      data[channel * 64 + square(piece.square, black)] = 1;
    }
  }

  // Lc0's fen_only mode pads all seven absent boards except at the start.
  // An en passant target identifies the pawn that just advanced two squares.
  if (placement !== start || black || rights !== "KQkq") {
    const stride = 13 * 64;
    data.copyWithin(stride, 0, stride);
    if (ep !== "-") {
      const target = stride + 6 * 64 + square(ep, black);
      data[target - 8] = 0;
      data[target + 8] = 1;
    }
    for (let i = 2; i < 8; i++) data.copyWithin(i * stride, stride, 2 * stride);
  }
  const auxiliary = [...(black ? "qkQK" : "QKqk")].map((r) => +rights.includes(r));
  auxiliary.push(+black, Number(halfmoves), 0, 1);
  auxiliary.forEach((v, i) => data.fill(v, (104 + i) * 64, (105 + i) * 64));
  return data;
}

function indices() {
  // Lc0 numbers queen rays and knight jumps by source, then destination.
  const map = new Map();
  for (let from = 0; from < 64; from++) {
    for (let to = 0; to < 64; to++) {
      const x = Math.abs(from % 8 - to % 8);
      const y = Math.abs((from >> 3) - (to >> 3));
      if (from !== to && (!x || !y || x === y || x * y === 2)) {
        map.set(from * 64 + to, map.size);
      }
    }
  }
  // Knight promotions share their ordinary move index. The other three
  // promotions have separate entries after the 1792 ordinary moves.
  for (let from = 48; from < 56; from++) {
    for (let to = 56; to < 64; to++) {
      if (Math.abs(from % 8 - to % 8) > 1) continue;
      for (const piece of "qrb") map.set(String(from * 64 + to) + piece, map.size);
    }
  }
  if (map.size !== 1858) throw new Error("Invalid Lc0 move map");
  return map;
}

const index = indices();

export function policyIndex(move) {
  const black = move.color === "b";
  const from = square(move.from, black);
  let to = square(move.to, black);
  // Only castling uses the rook square. A queen or rook can also move e1g1.
  if (move.isKingsideCastle()) to = 7;
  if (move.isQueensideCastle()) to = 0;
  const key = from * 64 + to;
  const promotion = move.promotion && move.promotion !== "n";
  const id = index.get(promotion ? String(key) + move.promotion : key);
  if (id === undefined) throw new Error("Unknown Maia move " + move.lan);
  return id;
}

export function legalPolicy(moves, logits) {
  if (logits.length !== 1858) throw new Error("Wrong Maia policy size");
  if (!moves.length) return {};
  const scores = moves.map((m) => logits[policyIndex(m)]);
  const max = Math.max(...scores);
  const weights = scores.map((s) => Math.exp(s - max));
  const sum = weights.reduce((a, b) => a + b);
  if (!Number.isFinite(sum)) throw new Error("Invalid Maia output");
  return Object.fromEntries(moves.map((m, i) => [m.lan, weights[i] / sum]));
}

export async function maiaBatch(ort, session, boards) {
  const output = boards.map(() => ({}));
  const legal = boards.map((board) => board.moves({ verbose: true }));
  const active = boards.map((_, i) => i).filter((i) => legal[i].length);
  if (!active.length) return output;
  const data = active.length === 1
    ? planes(boards[active[0]])
    : new Float32Array(active.length * 112 * 64);
  if (active.length > 1) active.forEach((i, j) => data.set(planes(boards[i]), j * 112 * 64));
  const tensor = new ort.Tensor("float32", data, [active.length, 112, 8, 8]);
  const result = await session.run({ "/input/planes": tensor }, ["/output/policy"]);
  const logits = result["/output/policy"].data;
  if (logits.length !== active.length * 1858) throw new Error("Wrong Maia output shape");
  active.forEach((i, j) => {
    output[i] = legalPolicy(legal[i], logits.subarray(j * 1858, (j + 1) * 1858));
  });
  return output;
}

export async function maiaPolicy(ort, session, board) {
  return (await maiaBatch(ort, session, [board]))[0];
}
