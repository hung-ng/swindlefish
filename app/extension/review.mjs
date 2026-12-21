import { EnginePool } from "../src/engine/stockfish";
import { parsePgn } from "../src/lichess/pgn";
import { reviewGameLazily } from "../src/review/lazy";
import { reviewGame } from "../src/review/pipeline";
import { maiaPrediction, releaseMaia } from "../src/model/maiaClient";
import { release } from "../candidate/bridge";
import { clockOffset } from "../candidate/calibration";

const output = document.querySelector("pre");
const start = performance.now();
const game = parsePgn(`[White "White"]
[Black "Black"]
[WhiteElo "1540"]
[BlackElo "1590"]
[TimeControl "60+0"]
[Result "1-0"]

1. e4 { [%clk 0:01:00] } e5 { [%clk 0:01:00] }
2. Bc4 { [%clk 0:00:41] } Nc6 { [%clk 0:00:19] }
3. Qh5 { [%clk 0:00:17] } Nf6 { [%clk 0:00:02] }
4. Qxf7# { [%clk 0:00:07] } 1-0`);
const pool = new EnginePool({ size: 1, threadsEach: 1 });
const cache = new Map();
try {
  const result = await reviewGameLazily({
    game, playerIsWhite: true, from: 5, concurrency: 2,
    analyser: { async analyse(fen, width) {
      const lines = await pool.analyse(fen, width);
      cache.set(fen, lines);
      return lines;
    } },
    onUpdate(_, done, count) {
      output.textContent = "Stockfish 16 · Depth 12\n" + done + " of " + count + " positions";
    },
  });
  const replay = await reviewGame(game, true, { async analyse(fen) { return cache.get(fen); } });
  if (cache.size !== 8 || result.positions.length !== 7 ||
      JSON.stringify(replay.positions) !== JSON.stringify(result.positions))
    throw new Error("Review paths disagree");
  const decisions = replay.positions.filter((r) => r.isReviewedPlayer && r.input.history);
  if (decisions.length !== 3) throw new Error("Missing decisions");
  for (const row of decisions) {
    const trial = maiaPrediction(row.input, cache.get(row.input.fen));
    if (!trial || !row.likelyMoves?.length || trial.risk === row.mistakeRisk ||
        !(row.mistakeRisk >= 0 && row.mistakeRisk <= 1) ||
        Math.abs(row.likelyMoves.reduce((s, m) => s + m.probability, 0) - 1) > 1e-6)
      throw new Error("Missing or invalid warning");
  }
  const final = decisions.at(-1);
  const shift = clockOffset("v6.1", "lichess", final.input.history);
  if (Math.abs(shift - 0.385350442905363 * 0.8) > 1e-8 || final.graded.scoreAfter !== 1)
    throw new Error("Clock or mate score mismatch");
  output.textContent = [
    "Passed · Stockfish 16 at depth 12", "7 plies · 8 positions", "3 updated warnings",
    "Sequential and lazy reviews agree", "Opponent clock 2s · Mate score 1",
    "Elapsed " + ((performance.now() - start) / 1000).toFixed(1) + "s",
  ].join("\n");
} catch (e) {
  output.textContent = String(e);
} finally {
  pool.dispose();
  releaseMaia();
  release();
}
