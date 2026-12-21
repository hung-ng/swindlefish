import { describe, expect, it } from "vitest";
import { initialClockForSide, parsePgn } from "./pgn";

const PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/abcd1234"]
[White "alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1523"]
[BlackElo "1488"]
[TimeControl "180+2"]

1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:02:58] } 2. Nf3 { [%clk 0:02:57] } 1-0`;

describe("parsePgn", () => {
  it("reads the header fields", () => {
    const game = parsePgn(PGN);
    expect(game.id).toBe("abcd1234");
    expect(game.white).toBe("alice");
    expect(game.black).toBe("bob");
    expect(game.whiteRating).toBe(1523);
    expect(game.blackRating).toBe(1488);
    expect(game.timeControl).toBe("180+2");
    expect(game.result).toBe("1-0");
  });

  it("derives the initial clock from the time control", () => {
    expect(parsePgn(PGN).initialClock).toBe(180);
  });

  it("produces one position per move", () => {
    expect(parsePgn(PGN).positions).toHaveLength(3);
  });

  it("records who was to move at each ply", () => {
    const [first, second, third] = parsePgn(PGN).positions;
    expect(first.stmIsWhite).toBe(true);
    expect(second.stmIsWhite).toBe(false);
    expect(third.stmIsWhite).toBe(true);
  });

  it("parses %clk tags into seconds and carries clocks forward", () => {
    const positions = parsePgn(PGN).positions;
    // 018 §7.1: a %clk tag reports the state its move *produced*, so it lands on
    // `*ClockAfter` and the frame's own clocks are the pre-move readings.
    expect(positions[0].whiteClock).toBe(180);
    expect(positions[0].whiteClockAfter).toBe(180);
    expect(positions[1].blackClock).toBe(180);
    expect(positions[1].blackClockAfter).toBe(178);
    // Ply 3 is White again, now carrying what ply 1's tag left them.
    expect(positions[2].whiteClock).toBe(180);
    expect(positions[2].whiteClockAfter).toBe(177);
    // Black had not moved before ply 1, so black's clock is still the start value.
    expect(positions[0].blackClock).toBe(180);
  });

  it("records SAN and UCI for each move", () => {
    const first = parsePgn(PGN).positions[0];
    expect(first.san).toBe("e4");
    expect(first.uci).toBe("e2e4");
  });

  it("gives a legal FEN for every position", () => {
    for (const position of parsePgn(PGN).positions) {
      expect(position.fen.split(" ")).toHaveLength(6);
    }
  });

  it("handles a game with no clock tags", () => {
    const noClocks = PGN.replace(/ \{ \[%clk [^\]]+\] \}/g, "");
    const positions = parsePgn(noClocks).positions;
    expect(positions).toHaveLength(3);
    expect(positions[0].whiteClock).toBe(180);
  });

  it("marks a game clock-tagged only when every move has a %clk tag", () => {
    expect(parsePgn(PGN).clockTagged).toBe(true);
    expect(parsePgn(PGN.replace(/ \{ \[%clk [^\]]+\] \}/g, "")).clockTagged).toBe(false);
    expect(parsePgn(PGN.replace(" { [%clk 0:02:58] }", "")).clockTagged).toBe(false);
  });

  it("reads Lichess-provided evals when present", () => {
    const withEval = PGN.replace("{ [%clk 0:03:00] }", "{ [%eval 0.31] [%clk 0:03:00] }");
    expect(parsePgn(withEval).positions[0].lichessEvalCp).toBe(31);
  });

  it("reads mate evals as a large centipawn score", () => {
    const withMate = PGN.replace("{ [%clk 0:03:00] }", "{ [%eval #3] [%clk 0:03:00] }");
    expect(parsePgn(withMate).positions[0].lichessEvalCp).toBe(10000);
    const losing = PGN.replace("{ [%clk 0:03:00] }", "{ [%eval #-2] [%clk 0:03:00] }");
    expect(parsePgn(losing).positions[0].lichessEvalCp).toBe(-10000);
  });

  it("keeps draw offers, evaluations and clocks on the same move", () => {
    const offered = PGN.replace(
      "{ [%clk 0:02:58] }",
      "{ Black offers draw }\r\n{ [%eval -0.13] } { [%clk 0:02:58] }",
    );
    const game = parsePgn(offered);
    expect(game.clockTagged).toBe(true);
    expect(game.positions[1].lichessEvalCp).toBe(-13);
    expect(game.positions[1].blackClockAfter).toBe(178);
    expect(game.positions[2].blackClock).toBe(178);
    expect(game.positions[2].whiteClockAfter).toBe(177);
  });

  it("never shifts a later reading onto a move without a comment", () => {
    const missing = PGN.replace(" { [%clk 0:02:58] }", "").replace(
      "{ [%clk 0:02:57] }", "{ [%eval 0.52] [%clk 0:02:57] }",
    );
    const { clockTagged, positions } = parsePgn(missing);
    expect(clockTagged).toBe(false);
    expect(positions[1].blackClockAfter).toBe(180);
    expect(positions[1].lichessEvalCp).toBeNull();
    expect(positions[2].lichessEvalCp).toBe(52);
    expect(positions[2].whiteClockAfter).toBe(177);
  });

  it("handles CRLF line endings, which Lichess actually serves", () => {
    const crlf = PGN.replace(/\n/g, "\r\n");
    // The tag's own reading is the post-move one (018 §7.1).
    expect(parsePgn(crlf).positions[1].blackClockAfter).toBe(178);
  });

  it("does not mistake a bracketed %clk tag for the end of the headers", () => {
    // Regression: locating the movetext with lastIndexOf("]") lands inside the
    // final move comment, because %clk tags are themselves bracketed — which
    // silently discards every clock and eval in the game.
    const positions = parsePgn(PGN).positions;
    expect(positions.some((p) => p.whiteClock !== 180 || p.blackClock !== 180)).toBe(true);
  });
});

const THINK_PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/think123"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1800"]
[BlackElo "1800"]
[TimeControl "180+0"]

1. e4 { [%clk 0:02:50] } 1... e5 { [%clk 0:02:40] } 2. Nf3 { [%clk 0:02:30] } 1-0`;

describe("clock alignment", () => {
  // Plan 018 §7.1: the %clk tag follows the SAN move and describes the state
  // *after* it. Pairing it with the pre-move FEN understated the mover's time by
  // however long they thought — and that value is fed straight to practicalScore
  // as stmClock, so it perturbed every cost, label, and Clock Tax figure.
  it("gives the mover their pre-move clock, not their post-move clock", () => {
    const game = parsePgn(THINK_PGN);
    // White started on 180 and had 170 after 1. e4: the reading while choosing
    // it was 180, not 170.
    expect(game.positions[0].whiteClock).toBe(180);
    expect(game.positions[0].whiteClockAfter).toBe(170);
  });

  it("carries the opponent's last known clock into the next frame", () => {
    const game = parsePgn(THINK_PGN);
    // At 2. Nf3 White has 170 left (spent on move 1) and Black has 160.
    expect(game.positions[2].whiteClock).toBe(170);
    expect(game.positions[2].blackClock).toBe(160);
    expect(game.positions[2].whiteClockAfter).toBe(150);
  });

  it("stores both the before and after positions", () => {
    const game = parsePgn(THINK_PGN);
    expect(game.positions[0].fen).toContain(" w ");
    expect(game.positions[0].fenAfter).toContain(" b ");
  });
});

const NO_HEADERS_PGN = `[Event "Casual game"]
[Site "https://lichess.org/nohdr123"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "-"]

1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:02:58] } 1-0`;

describe("nullable source metadata", () => {
  it("reports missing ratings as null rather than inventing 1500", () => {
    // Plan 018 §4.2: the interface must not expose fabricated ratings. A game
    // with no Elo header has to stay distinguishable from a real 1500 game.
    const game = parsePgn(NO_HEADERS_PGN);
    expect(game.whiteRating).toBeNull();
    expect(game.blackRating).toBeNull();
  });

  it("reports an unparseable TimeControl as a null clock", () => {
    const game = parsePgn(NO_HEADERS_PGN);
    expect(game.initialClock).toBeNull();
  });

  it("still reads ratings and clocks when the headers are present", () => {
    const game = parsePgn(PGN);
    expect(game.whiteRating).toBe(1523);
    expect(game.blackRating).toBe(1488);
    expect(game.initialClock).toBe(180);
  });
});

// Captured from https://lichess.org/game/export/q7ZvsdUF — a real export, trimmed
// to its first moves. White berserked: the TimeControl header says 300s, but white
// actually started on 150s. Taken verbatim so the format is not idealised.
const REAL_BERSERK_PGN = `[Event "2017 Winter Marathon"]
[Site "https://lichess.org/q7ZvsdUF"]
[White "Lance5500"]
[Black "TryingHard87"]
[Result "1/2-1/2"]
[GameId "q7ZvsdUF"]
[WhiteElo "2389"]
[BlackElo "2498"]
[WhiteBerserk "true"]
[TimeControl "300+3"]

1. d4 { [%eval 0.08] [%clk 0:02:30] } 1... d5 { [%eval 0.07] [%clk 0:05:00] } 2. c4 { [%eval 0.1] [%clk 0:02:29] } 2... c6 { [%eval 0.14] [%clk 0:05:03] } 1/2-1/2`;

describe("parsePgn on a real Lichess export", () => {
  it("reads the GameId header in preference to the Site URL", () => {
    expect(parsePgn(REAL_BERSERK_PGN).id).toBe("q7ZvsdUF");
  });

  it("parses evals and clocks from the same comment", () => {
    const first = parsePgn(REAL_BERSERK_PGN).positions[0];
    expect(first.lichessEvalCp).toBe(8);
    expect(first.whiteClock).toBe(150);
  });

  it("takes each side's starting clock from their own first %clk tag", () => {
    // White berserked to 150s while black kept the full 300s. Trusting the
    // TimeControl header would invent 150s of clock tax for white on move one.
    const game = parsePgn(REAL_BERSERK_PGN);
    expect(game.positions[0].whiteClock).toBe(150);
    expect(game.positions[0].blackClock).toBe(300);
    expect(game.initialClock).toBe(300);
  });

  it("retains the side-specific clock reference for a berserked player", () => {
    const game = parsePgn(REAL_BERSERK_PGN);
    expect(initialClockForSide(game, true)).toBe(150);
    expect(initialClockForSide(game, false)).toBe(300);
  });

  it("keeps the increment out of the initial clock", () => {
    expect(parsePgn(REAL_BERSERK_PGN).timeControl).toBe("300+3");
  });
});

describe("how the game ended", () => {
  // The evaluation bar reads the final position differently depending on this:
  // a game that is practically over is shown as decided, while a resignation
  // keeps its evaluation so "resigned in a playable position" stays visible.
  const ended = (headers: string, movetext: string) =>
    parsePgn(
      `[Event "Rated blitz game"]\n[Site "https://lichess.org/end12345"]\n` +
        `[White "alice"]\n[Black "bob"]\n${headers}\n[TimeControl "180+0"]\n\n${movetext}`,
    ).ending;

  it("detects checkmate from the board, not the header", () => {
    // Scholar's mate. The result token alone cannot tell this from a resignation.
    expect(
      ended(`[Result "1-0"]`, "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0"),
    ).toBe("checkmate");
  });

  it("detects stalemate from the board", () => {
    expect(
      ended(
        `[Result "1/2-1/2"]`,
        "1. e3 a5 2. Qh5 Ra6 3. Qxa5 h5 4. Qxc7 Rah6 5. h4 f6 6. Qxd7+ Kf7 " +
          "7. Qxb7 Qd3 8. Qxb8 Qh7 9. Qxc8 Kg6 10. Qe6 1/2-1/2",
      ),
    ).toBe("stalemate");
  });

  it("detects insufficient material from the board", () => {
    expect(
      ended(
        `[Result "1/2-1/2"]\n[SetUp "1"]\n[FEN "7k/8/8/8/8/8/8/K7 w - - 0 1"]`,
        "1. Kb1 1/2-1/2",
      ),
    ).toBe("insufficient-material");
  });

  it("detects threefold repetition from the move history", () => {
    expect(
      ended(
        `[Result "1/2-1/2"]`,
        "1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8 1/2-1/2",
      ),
    ).toBe("repetition");
  });

  it("detects the fifty-move rule from the board clock", () => {
    expect(
      ended(
        `[Result "1/2-1/2"]\n[SetUp "1"]\n[FEN "7k/8/8/8/8/8/8/K6R w - - 99 1"]`,
        "1. Rh2+ 1/2-1/2",
      ),
    ).toBe("fifty-move");
  });

  it("uses an explicit agreement from the source", () => {
    expect(
      ended(
        `[Result "1/2-1/2"]\n[Termination "Game drawn by agreement"]`,
        "1. e4 e5 1/2-1/2",
      ),
    ).toBe("agreement");
  });

  it("reads a time forfeit from the Termination header", () => {
    // Nothing on the board says the flag fell, so this can only come from here.
    expect(ended(`[Result "1-0"]\n[Termination "Time forfeit"]`, "1. e4 e5 1-0")).toBe(
      "timeout",
    );
  });

  it("reads chess.com's own wording for a timeout", () => {
    expect(
      ended(`[Result "1-0"]\n[Termination "alice won on time"]`, "1. e4 e5 1-0"),
    ).toBe("timeout");
  });

  it("calls an ordinary decisive finish a resignation", () => {
    // Lichess writes "Normal" for a resignation, which is the common case and
    // the one whose evaluation must survive.
    expect(ended(`[Result "1-0"]\n[Termination "Normal"]`, "1. e4 e5 1-0")).toBe(
      "resignation",
    );
  });

  it("keeps a draw generic when the source gives no reason", () => {
    expect(ended(`[Result "1/2-1/2"]\n[Termination "Normal"]`, "1. e4 e5 1/2-1/2")).toBe(
      "draw",
    );
  });

  it("leaves an unfinished game unknown", () => {
    expect(ended(`[Result "*"]`, "1. e4 e5 *")).toBe("unknown");
  });
});

describe("increment", () => {
  const withTc = (tc: string) => `[Event "G"]
[Site "https://lichess.org/inc1"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "${tc}"]

1. e4 { [%clk 0:03:00] } 1-0`;

  it("reads the increment from the TimeControl header", () => {
    expect(parsePgn(withTc("180+2")).increment).toBe(2);
  });

  it("preserves the declared zero base when the clock starts on increment alone", () => {
    const game = parsePgn(withTc("0+1"));
    expect(game.initialClock).toBe(0);
    expect(game.positions[0].whiteClock).toBe(0);
    expect(game.positions[0].blackClock).toBe(0);
    expect(game.increment).toBe(1);
    for (const time of ["0", "0+0", "+1", "0+bad"]) {
      expect(parsePgn(withTc(time)).initialClock).toBeNull();
    }
  });

  it("reads a zero increment as zero, not null", () => {
    // Distinguishable from "unknown": 3+0 is a real, known increment.
    expect(parsePgn(withTc("180+0")).increment).toBe(0);
  });

  it("treats a bare numeric TimeControl as a known zero increment", () => {
    expect(parsePgn(withTc("600")).increment).toBe(0);
  });

  it("reports null when TimeControl is absent or unparseable", () => {
    // Plan 018 §4.2: an unknown value must not render as a real one.
    const noHeader = `[Event "G"]
[Site "https://lichess.org/inc2"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]

1. e4 1-0`;
    expect(parsePgn(noHeader).increment).toBeNull();
    expect(parsePgn(withTc("-")).increment).toBeNull();
  });

  it("reports zero increment for a berserked game", () => {
    // Berserk removes the increment entirely while the header still shows it.
    const berserk = `[Event "G"]
[Site "https://lichess.org/inc3"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "180+2"]
[WhiteBerserk "true"]

1. e4 { [%clk 0:01:28] } 1-0`;
    expect(parsePgn(berserk).increment).toBe(0);
  });
});

describe("playedAt", () => {
  const headers = (extra: string) => `[Event "Rated blitz game"]
[Site "https://lichess.org/pa123456"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "180+0"]
${extra}

1. e4 e5 1-0`;

  it("reads Lichess's UTCDate and UTCTime", () => {
    const game = parsePgn(headers(`[UTCDate "2026.07.17"]\n[UTCTime "14:32:05"]`));
    expect(game.playedAt).toBe(Date.parse("2026-07-17T14:32:05Z"));
  });

  it("falls back to chess.com's EndTime when there is no UTCTime", () => {
    const game = parsePgn(headers(`[UTCDate "2026.07.17"]\n[EndTime "09:15:00"]`));
    expect(game.playedAt).toBe(Date.parse("2026-07-17T09:15:00Z"));
  });

  it("accepts a date with no time at all, as midnight UTC", () => {
    // The date alone is enough to place a game in a list; discarding the game
    // for want of a time would lose more than it protects.
    const game = parsePgn(headers(`[UTCDate "2026.07.17"]`));
    expect(game.playedAt).toBe(Date.parse("2026-07-17T00:00:00Z"));
  });

  it("is null when no date header is present", () => {
    expect(parsePgn(headers("")).playedAt).toBeNull();
  });

  it("is null rather than NaN for an unparseable date", () => {
    expect(parsePgn(headers(`[UTCDate "????.??.??"]`)).playedAt).toBeNull();
  });

  it("reads the date as UTC, not as local time", () => {
    // Parsing "2026.07.17" as local would shift the game across a day boundary
    // for any reader west of GMT.
    const game = parsePgn(headers(`[UTCDate "2026.07.17"]\n[UTCTime "00:30:00"]`));
    expect(new Date(game.playedAt!).getUTCDate()).toBe(17);
  });
});
