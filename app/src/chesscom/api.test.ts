import { describe, expect, it } from "vitest";
import { parsePgn } from "../lichess/pgn";

// Captured verbatim from api.chess.com/pub/player/hikaru/games/2026/07.
// chess.com writes `{[%clk ...]}` with no space, decimal seconds, `Site
// "Chess.com"` rather than a URL, and — the structural difference from Lichess —
// no `%eval` at all (0 of 588 games in that archive carried one).
const CHESSCOM_PGN = `[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.07.17"]
[Round "-"]
[White "oniichanuwu7"]
[Black "Hikaru"]
[Result "0-1"]
[Timezone "UTC"]
[ECO "B06"]
[UTCDate "2026.07.17"]
[UTCTime "19:02:53"]
[WhiteElo "2858"]
[BlackElo "3449"]
[TimeControl "180"]
[Termination "Hikaru won - game abandoned"]
[Link "https://www.chess.com/game/live/171708382224"]

1. e4 {[%clk 0:03:00]} 1... g6 {[%clk 0:03:00]} 2. d4 {[%clk 0:02:58.5]} 2... Bg7 {[%clk 0:02:59.9]} 3. Nc3 {[%clk 0:02:57.8]} 3... c5 {[%clk 0:02:59.6]} 4. dxc5 {[%clk 0:02:57.7]} 4... Qa5 {[%clk 0:02:58.8]} 5. Bd2 {[%clk 0:02:56.9]} 5... Qxc5 {[%clk 0:02:58.5]} 6. Nd5 {[%clk 0:02:55.5]} 6... b6 {[%clk 0:02:57.7]} 7. Bb4 {[%clk 0:02:52.4]} 7... Qc6 {[%clk 0:02:57]} 0-1`;

describe("parsePgn on a real chess.com export", () => {
  const game = parsePgn(CHESSCOM_PGN);

  it("reads players and ratings", () => {
    expect(game.white).toBe("oniichanuwu7");
    expect(game.black).toBe("Hikaru");
    expect(game.whiteRating).toBe(2858);
    expect(game.blackRating).toBe(3449);
  });

  it("takes the id from Link, since Site is not a URL", () => {
    // Without this every chess.com game would be called "Chess.com".
    expect(game.id).toBe("171708382224");
  });

  it("reads a bare-seconds TimeControl with no increment", () => {
    expect(game.timeControl).toBe("180");
    expect(game.initialClock).toBe(180);
    expect(game.increment).toBe(0);
  });

  it("parses clocks written without a space after the brace", () => {
    // Lichess writes `{ [%clk ...] }`, chess.com writes `{[%clk ...]}`.
    expect(game.positions.every((p) => p.whiteClock !== null)).toBe(true);
    expect(game.positions.every((p) => p.blackClock !== null)).toBe(true);
  });

  it("keeps decimal seconds", () => {
    // The tag's own reading is the post-move clock (018 §7.1); the frame's
    // `*Clock` is the pre-move value carried in from the previous tag.
    const last = game.positions[game.positions.length - 1];
    expect(last.whiteClockAfter).toBeCloseTo(172.4, 6);
    expect(last.blackClock).toBeCloseTo(177.7, 6);
  });

  it("produces one position per ply with a legal FEN", () => {
    expect(game.positions).toHaveLength(14);
    expect(game.positions.every((p) => p.fen.split(" ").length === 6)).toBe(true);
  });

  it("carries no Lichess evals, so nothing can be seeded", () => {
    // The reason chess.com review needs a real search for every position.
    expect(game.positions.every((p) => p.lichessEvalCp === null)).toBe(true);
  });

  it("reads the result", () => {
    expect(game.result).toBe("0-1");
  });
});
