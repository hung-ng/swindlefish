import { describe, expect, it } from "vitest";
import { parsePgn } from "./lichess/pgn";
import { playerSide } from "./playerSide";

const PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/abcd1234"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]

1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:02:58] } 1-0`;

describe("playerSide", () => {
  const game = parsePgn(PGN);

  it("finds the player as white", () => {
    expect(playerSide(game, "Alice")).toBe("white");
  });

  it("finds the player as black", () => {
    expect(playerSide(game, "bob")).toBe("black");
  });

  it("ignores case, since Lichess usernames are case-insensitive", () => {
    expect(playerSide(game, "alice")).toBe("white");
    expect(playerSide(game, "BOB")).toBe("black");
  });

  it("ignores surrounding whitespace from the input field", () => {
    expect(playerSide(game, "  alice  ")).toBe("white");
  });

  it("returns null when the name matches neither player", () => {
    // Reviewing white's moves as if they were the user's would misattribute
    // every mistake in the game, so this must not fall back to a side.
    expect(playerSide(game, "carol")).toBeNull();
  });
});
