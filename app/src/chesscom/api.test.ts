import { describe, expect, it } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { parseArchiveGames, pregameRatings, type ArchiveGame } from "./api";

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

function archiveGame(
  white: [string, number],
  black: [string, number],
  timeClass = "blitz",
  rated = true,
): ArchiveGame {
  return {
    rules: "chess",
    rated,
    time_class: timeClass,
    white: { username: white[0], rating: white[1] },
    black: { username: black[0], rating: black[1] },
    pgn: CHESSCOM_PGN.replace("2858", String(white[1])).replace("3449", String(black[1])),
  };
}

describe("pre-game ratings from the owner's archive", () => {
  it("takes the owner's rating from their previous game and moves the opponent's back", () => {
    const games = [
      archiveGame(["Alice", 1500], ["bob", 1490]),
      // Alice won: 1500 -> 1508. Her opponent, published after the game at 1592,
      // is estimated at 1592 + 8 before it.
      archiveGame(["carol", 1592], ["alice", 1508]),
    ];
    expect(pregameRatings(games, "ALICE")).toEqual([null, { white: 1600, black: 1500 }]);
  });

  it("chains each time class separately and skips unrated games", () => {
    const games = [
      archiveGame(["alice", 1500], ["bob", 1500], "blitz"),
      archiveGame(["alice", 1200], ["bob", 1200], "bullet"),
      archiveGame(["alice", 1700], ["dan", 1700], "blitz", false),
      archiveGame(["alice", 1490], ["erin", 1510], "blitz"),
    ];
    expect(pregameRatings(games, "alice")).toEqual([
      null,
      null,
      null,
      { white: 1500, black: 1500 },
    ]);
  });

  it("replaces the parsed ratings only where a pre-game rating was found", () => {
    const games = [
      archiveGame(["alice", 1500], ["bob", 1490]),
      archiveGame(["carol", 1592], ["alice", 1508]),
    ];
    const parsed = parseArchiveGames(games, "alice");
    expect(parsed.map((g) => g.archiveRatings)).toEqual(["published", "estimated"]);
    expect([parsed[0].whiteRating, parsed[0].blackRating]).toEqual([1500, 1490]);
    expect([parsed[1].whiteRating, parsed[1].blackRating]).toEqual([1600, 1500]);
  });
});
