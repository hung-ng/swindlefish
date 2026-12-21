import assert from "node:assert/strict";
import test from "node:test";
import { Chess } from "../../app/node_modules/chess.js/dist/cjs/chess.js";
import {
  legalPolicy, maiaBatch, maiaPolicy, nearestBand, planes, policyIndex,
} from "../scripts/maia_v62.mjs";

function move(board, uci) {
  return board.moves({ verbose: true }).find((m) => m.lan === uci);
}

test("Maia clamps ratings and breaks ties toward the lower band", () => {
  assert.deepEqual([500, 1150, 1151, 1400, 1850, 3000].map(nearestBand),
    [1100, 1100, 1200, 1400, 1800, 1900]);
  assert.throws(() => nearestBand(NaN), /rating/);
});

test("opening history stays empty and black sees ranks reversed", () => {
  const start = new Chess();
  const x = planes(start);
  assert.equal(x.length, 112 * 64);
  assert.equal(x[8], 1);
  assert.equal(x[6 * 64 + 48], 1);
  assert(!x.slice(13 * 64, 104 * 64).some(Boolean));
  const b = new Chess("r3k2r/7p/8/8/8/8/P7/R3K2R b Kq - 31 44");
  const p = planes(b);
  for (let i = 0; i < 8; i++) {
    assert.equal(p[13 * 64 * i + 15], 1);
    assert.equal(p[13 * 64 * i + 6 * 64 + 48], 1);
    assert.equal(p[13 * 64 * i + 12 * 64], 0);
  }
  assert.deepEqual([104, 105, 106, 107, 108, 109, 110, 111].map((i) => p[i * 64]),
    [1, 0, 0, 1, 1, 31, 0, 1]);
});

test("the previous board undoes the en passant pawn push for either color", () => {
  for (const fen of ["7k/8/8/2Pp4/8/8/8/7K w - d6 0 22", "7k/8/8/8/2pP4/8/8/7K b - d3 0 22"]) {
    const data = planes(new Chess(fen));
    assert.equal(data[6 * 64 + 35], 1);
    for (let i = 1; i < 8; i++) {
      const pawn = (13 * i + 6) * 64;
      assert.equal(data[pawn + 35], 0);
      assert.equal(data[pawn + 51], 1);
    }
  }
});

test("move indices agree with Lc0 for black, castling, rooks and promotions", () => {
  assert.equal(policyIndex(move(new Chess(), "e2e4")), 322);
  const castle = new Chess("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 19 30");
  const rook = new Chess("7k/8/8/8/8/8/1K6/4R3 w - - 0 30");
  assert.equal(policyIndex(move(castle, "e8g8")), policyIndex(move(rook, "e1h1")));
  assert.equal(policyIndex(move(castle, "e8c8")), policyIndex(move(rook, "e1a1")));
  assert.notEqual(policyIndex(move(castle, "e8g8")), policyIndex(move(rook, "e1g1")));
  const promo = new Chess("6k1/8/8/8/8/8/p7/6K1 b - - 0 31");
  const indices = [..."qrbn"].map((p) => policyIndex(move(promo, "a2a1" + p)));
  assert.deepEqual(indices.slice(0, 3), [1792, 1793, 1794]);
  assert(indices[3] < 1792);
});

test("softmax normalizes over legal moves, even with large or negative logits", () => {
  const board = new Chess();
  const logits = new Float32Array(1858).fill(1e6);
  const moves = ["e2e4", "c2c4"].map((uci) => move(board, uci));
  for (const m of moves) logits[policyIndex(m)] = -1000;
  assert.deepEqual(legalPolicy(moves, logits), { e2e4: 0.5, c2c4: 0.5 });
  logits[322] = NaN;
  assert.throws(() => legalPolicy(moves, logits), /Invalid/);
  assert.throws(() => legalPolicy(moves, []), /size/);
});

test("batches preserve order, skip terminal positions and validate output size", async () => {
  const board = new Chess();
  const mate = new Chess("7k/6Q1/6K1/8/8/8/8/8 b - - 0 41");
  const ort = { Tensor: class {
    constructor(type, values, shape) {
      assert.equal(type, "float32");
      assert.equal(values.length, 2 * 112 * 64);
      assert.deepEqual(shape, [2, 112, 8, 8]);
    }
  } };
  const data = new Float32Array(1858 * 2);
  data[322] = 8;
  const session = { run: async () => ({ "/output/policy": { data } }) };
  const result = await maiaBatch(ort, session, [board, mate, board]);
  assert(result[0].e2e4 > 0.99);
  assert.deepEqual(result[1], {});
  assert.equal(result[2].e2e4, 0.05);
  assert.deepEqual(await maiaPolicy(null, null, mate), {});
  await assert.rejects(maiaBatch(ort, {
    run: async () => ({ "/output/policy": { data: data.slice(1) } }),
  }, [board, board]), /shape/);
});
