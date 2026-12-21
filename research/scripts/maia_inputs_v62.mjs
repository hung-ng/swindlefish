// Feed the same encoder to the native runtime to isolate WebAssembly rounding.
import { readFileSync } from "node:fs";
import { Chess } from "../../app/node_modules/chess.js/dist/cjs/chess.js";
import { planes, policyIndex } from "./maia_v62.mjs";

for (const { fen } of JSON.parse(readFileSync(0, "utf8"))) {
  const board = new Chess(fen);
  const moves = board.moves({ verbose: true }).map((m) => [m.lan, policyIndex(m)]);
  console.log(JSON.stringify({ data: [...planes(board)], moves }));
}
