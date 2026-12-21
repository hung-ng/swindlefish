/** Read each live pre-move forecast from the app, excluding the final position. */
import assert from "node:assert/strict";
import { createInterface } from "node:readline";
import { ACTIVE_CURVE } from "../../data/openings/modules/curve.mjs";
import { parsePgn } from "../../data/openings/modules/pgn.mjs";
import { assembleReview } from "../../data/openings/modules/pipeline.mjs";
import { prepareCurve } from "../../data/openings/modules/scores.mjs";

assert.equal(ACTIVE_CURVE, "v6.1");
await prepareCurve();
for await (const text of createInterface({ input: process.stdin })) {
  const { job, lines } = JSON.parse(text);
  const game = parsePgn(job.pgn);
  assert(game.clockTagged && game.positions.length === job.plies);
  const searches = lines.map((list) =>
    list.map(([uci, evalCp, mate], i) => ({
      uci,
      evalCp,
      isMate: mate !== null,
      mateMoves: mate ?? undefined,
      rank: i + 1,
      pv: [uci],
    })),
  );
  const review = assembleReview(game, job.white, searches);
  assert.equal(review.length, job.plies);
  console.log(JSON.stringify(review.map((r) => 1 - r.beforeForecast.score)));
}
