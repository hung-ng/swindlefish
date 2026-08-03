import { describe, expect, it } from "vitest";
import { splitGames } from "./api";
import { parsePgn } from "./pgn";

function game(id: string, white: string): string {
  return `[Event "Rated blitz game"]
[Site "https://lichess.org/${id}"]
[White "${white}"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]

1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:02:58] } 1-0`;
}

describe("splitGames", () => {
  it("returns nothing for an empty stream", () => {
    expect(splitGames("")).toEqual([]);
    expect(splitGames("\n\n  \n")).toEqual([]);
  });

  it("returns a single game unchanged", () => {
    expect(splitGames(game("aaa", "alice"))).toHaveLength(1);
  });

  it("splits two games on the blank line before the next Event header", () => {
    const stream = `${game("aaa", "alice")}\n\n${game("bbb", "carol")}`;
    const parts = splitGames(stream);
    expect(parts).toHaveLength(2);
    expect(parsePgn(parts[0]).id).toBe("aaa");
    expect(parsePgn(parts[1]).id).toBe("bbb");
  });

  it("does not cut a game at the blank line between its headers and moves", () => {
    // Every PGN has one, so a naive blank-line split halves each game.
    const parts = splitGames(game("aaa", "alice"));
    expect(parts).toHaveLength(1);
    expect(parsePgn(parts[0]).positions).toHaveLength(2);
  });

  it("handles CRLF streams", () => {
    const stream = `${game("aaa", "alice")}\n\n${game("bbb", "carol")}`.replace(/\n/g, "\r\n");
    expect(splitGames(stream)).toHaveLength(2);
  });

  it("tolerates a trailing newline at the end of the stream", () => {
    expect(splitGames(`${game("aaa", "alice")}\n\n${game("bbb", "carol")}\n\n`)).toHaveLength(2);
  });
});
