/** Compare the disputed grades again with the same histories and depth-14 board scores. */
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { assembleReview, parsePgn, read, candidates } from "./recorded.mjs";

const result = { games: 0, decisions: 0, agreedWith12: 0, agreedWith11: 0, historyDependent: 0 };
const { study, games } = await read("depth14.json");
for (const { name, cases } of games) {
  const game = await read("games/" + name);
  assert.equal(study, game.study);
  const parsed = parsePgn(game.game.pgn);
  const review = (lines) => assembleReview(parsed, game.game.white, lines);
  const original = ["nnue", "fast"].map((mode) =>
    game.modes[mode].map((row) => candidates(row.moves)),
  );
  const initial = original.map(review);
  const previous = result.decisions;
  for (const { index, moves, costs } of cases) {
    const mistakeAt12 = costs[0] > 0.1;
    assert.notEqual(mistakeAt12, costs[1] > 0.1);
    const current = initial.map((review) => review[index].graded.cost > 0.1);
    if (current[0] === current[1]) {
      // Older replays also disputed a terminal move, now settled by the board.
      assert.equal(index, parsed.positions.length - 1);
      assert(["checkmate", "stalemate", "insufficient-material", "repetition", "fifty-move"].includes(parsed.ending));
      continue;
    }
    const verdicts = original.map((lines, i) => {
      assert(Math.abs(initial[i][index].graded.cost - costs[i]) < 1e-10);
      const edited = lines.slice();
      edited[index] = candidates(moves[0]);
      edited[index + 1] = candidates(moves[1]);
      return review(edited)[index].graded.cost > 0.1;
    });
    result.decisions++;
    if (verdicts[0] !== verdicts[1]) result.historyDependent++;
    else if (verdicts[0] === mistakeAt12) result.agreedWith12++;
    else result.agreedWith11++;
  }
  if (result.decisions > previous) result.games++;
}
assert.equal(
  result.decisions,
  (await read("../../docs/depth11-endings.json")).versusDepth11.nnue.mistakes,
);
await writeFile(resolve("../docs/depth11-threshold.json"), JSON.stringify(result, null, 2) + "\n");
console.log(result);
