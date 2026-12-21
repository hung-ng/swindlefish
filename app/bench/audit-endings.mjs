/** Compare frozen depth-study labels with grades after the terminal board fix. */
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { assembleReview, parsePgn, read, candidates } from "./recorded.mjs";

const modes = ["classical", "nnue", "fast"];
const changes = Object.fromEntries(modes.map((m) => [m, {
  labels: 0, costs: 0, mistakesRemoved: 0, reviewedLabels: 0, reviewedCosts: 0,
}]));
const pairStats = () => ({ labels: 0, mistakes: 0, bestGood: 0, over5: 0, meanCostShift: 0 });
const pairs = { nnue: pairStats(), classical: pairStats() };
const counts = { games: 0, turns: 0, reviewed: 0, checkmates: 0, changes, versusDepth11: pairs };
const { study } = await read("depth14.json");
for (let id = 128; id < 384; id++) {
  const name = "/" + String(id).padStart(4, "0") + ".json";
  const raw = await read("games" + name);
  assert.equal(study, raw.study);
  const game = parsePgn(raw.game.pgn);
  counts.games++;
  if (game.ending === "checkmate") counts.checkmates++;
  counts.turns += game.positions.length - 1;
  const reviews = {};
  for (const mode of modes) {
    const before = await read(mode + "-replay" + name);
    const review = assembleReview(game, raw.game.white, raw.modes[mode].map((s) => candidates(s.moves)));
    assert.equal(before.rows.length, review.length);
    reviews[mode] = review;
    const delta = changes[mode];
    for (let i = 1; i < review.length; i++) {
      const p = review[i];
      const row = before.rows[i];
      assert.equal(row.ply, p.ply);
      assert(Math.abs(p.graded.scoreBefore - row.played) < 1e-10);
      const label = row.label !== p.classification.label;
      const cost = Math.abs(p.graded.cost - row.cost) > 1e-10;
      if (label || cost) assert.equal(i, review.length - 1);
      delta.labels += Number(label);
      delta.costs += Number(cost);
      if (row.own) {
        delta.reviewedLabels += Number(label);
        delta.reviewedCosts += Number(cost);
      }
      if (row.cost > 0.1 && p.graded.cost <= 0.1) delta.mistakesRemoved++;
    }
  }
  for (const [i, fast] of reviews.fast.entries()) {
    if (!i || !fast.isReviewedPlayer) continue;
    counts.reviewed++;
    for (const [mode, pair] of Object.entries(pairs)) {
      const other = reviews[mode][i];
      pair.labels += Number(fast.classification.label !== other.classification.label);
      const labels = [fast.classification.label, other.classification.label];
      pair.bestGood += Number(labels.includes("best") && labels.includes("good"));
      const diff = Math.abs(fast.graded.cost - other.graded.cost);
      pair.over5 += Number(diff > 0.05);
      pair.meanCostShift += diff;
      pair.mistakes += Number((fast.graded.cost > 0.1) !== (other.graded.cost > 0.1));
    }
  }
}
for (const pair of Object.values(pairs)) pair.meanCostShift /= counts.reviewed;
// Fresh replays already have the corrected terminal grades. Only the original
// browser cache can reproduce the historical changes, so keep the two apart.
const published = await read("../../docs/depth11-endings.json");
const { changes: historical, ...expected } = published;
const { changes: measured, ...actual } = counts;
assert.deepEqual(actual, expected);
if (Object.values(measured).some((delta) => delta.costs || delta.labels)) {
  assert.deepEqual(measured, historical);
}
await writeFile("../data/depth11/endings-check.json", JSON.stringify(counts, null, 2) + "\n");
console.log(counts);
