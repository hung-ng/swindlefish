import { Chess } from "chess.js";
import { useState } from "react";
import type { Candidate } from "./engine/stockfish";
import { parsePgn, type ParsedGame } from "./lichess/pgn";
import { LABEL_COPY, type MoveLabel } from "./review/classification";
import type { ReviewedGame, ReviewedPosition } from "./review/verdict";
import { ReviewWorkspace } from "./components/ReviewWorkspace";

export type RenderedFixture =
  | "incomplete"
  | "unlock"
  | "moments"
  | "detail"
  | "scratch"
  | "promotion"
  | "failed"
  | "game-long"
  | "game-empty";

const FIXTURES = new Set<RenderedFixture>([
  "incomplete",
  "unlock",
  "moments",
  "detail",
  "scratch",
  "promotion",
  "failed",
  "game-long",
  "game-empty",
]);

export function renderedFixtureFrom(search: string): RenderedFixture | null {
  const value = new URLSearchParams(search).get("renderFixture") as RenderedFixture | null;
  return value && FIXTURES.has(value) ? value : null;
}

const OPENING_MOVES = `
1. e4 { [%clk 0:02:58] } e5 { [%clk 0:02:57] }
2. Nf3 { [%clk 0:02:50] } Nc6 { [%clk 0:02:49] }
3. Bb5 { [%clk 0:02:39] } a6 { [%clk 0:02:38] }
4. Ba4 { [%clk 0:02:30] } Nf6 { [%clk 0:02:26] }
5. O-O { [%clk 0:02:18] } Be7 { [%clk 0:02:17] }
6. Re1 { [%clk 0:02:00] } b5 { [%clk 0:02:06] }
7. Bb3 { [%clk 0:01:42] } d6 { [%clk 0:01:53] }
8. c3 { [%clk 0:01:24] } O-O { [%clk 0:01:36] }
9. h3 { [%clk 0:01:05] } Nb8 { [%clk 0:01:22] }
10. d4 { [%clk 0:00:41] } Nbd7 { [%clk 0:01:10] } 1-0`;

function openingPgn(args: { names?: "long"; clock?: boolean; short?: boolean } = {}): string {
  const white = args.names === "long"
    ? "Alexandria-Cassandra Verylongsurname"
    : "Alexandra";
  const black = args.names === "long"
    ? "Bartholomew-Maximilian Longsurname"
    : "Basil";
  const clock = args.clock === false ? "" : '[TimeControl "180+0"]\n';
  const score = args.short ? OPENING_MOVES.split("\n5.")[0] + " 1-0" : OPENING_MOVES;
  const moves = args.clock === false ? score.replaceAll(/\s*\{ \[%clk [^}]+\] \}/g, "") : score;
  return `[Event "Rendered fixture"]
[Site "https://lichess.org/rendered-fixture"]
[White "${white}"]
[Black "${black}"]
[Result "1-0"]
[WhiteElo "1812"]
[BlackElo "1789"]
${clock}
${moves}`;
}

const PROMOTION_PGN = `[Event "Rendered promotion fixture"]
[Site "https://lichess.org/rendered-promotion"]
[White "Alexandra"]
[Black "Basil"]
[Result "*"]
[WhiteElo "1812"]
[BlackElo "1789"]
[TimeControl "180+0"]
[SetUp "1"]
[FEN "8/P7/8/8/8/8/7k/5K2 w - - 0 1"]

1. Ke2 *`;

const MOMENT_LABELS = new Map<number, MoveLabel>([
  [1, "great"],
  [3, "blunder"],
  [5, "mistake"],
  [7, "great"],
  [9, "blunder"],
]);

function costFor(label: MoveLabel): number {
  if (label === "blunder") return 0.31;
  if (label === "mistake") return 0.16;
  if (label === "inaccuracy") return 0.08;
  if (label === "good") return 0.04;
  return 0.01;
}

function fixturePosition(
  game: ParsedGame,
  index: number,
  mode: "moments" | "quiet",
): ReviewedPosition {
  const position = game.positions[index];
  const isReviewedPlayer = position.stmIsWhite;
  const label = isReviewedPlayer && mode === "moments"
    ? (MOMENT_LABELS.get(position.ply) ?? "best")
    : "best";
  const cost = costFor(label);
  const moverScoreBefore = 0.68 - (index % 4) * 0.04;
  const moverScoreAfter = Math.max(0.08, moverScoreBefore - cost);
  const stmClock = position.stmIsWhite
    ? position.whiteClock
    : position.blackClock;
  const oppClock = position.stmIsWhite
    ? position.blackClock
    : position.whiteClock;

  return {
    ply: position.ply,
    input: {
      evalCp: 140 - index * 14,
      stmRating: position.stmIsWhite ? game.whiteRating ?? 1500 : game.blackRating ?? 1500,
      oppRating: position.stmIsWhite ? game.blackRating ?? 1500 : game.whiteRating ?? 1500,
      stmClock: stmClock ?? 180,
      oppClock: oppClock ?? 180,
    },
    graded: {
      cost,
      scoreBefore: moverScoreBefore,
      scoreAfter: moverScoreAfter,
      baseLabel: label,
      k: label === "great" ? 1 : 12,
      candidateCount: 20,
      narrowNote: null,
    },
    classification: {
      label,
      symbol: LABEL_COPY[label].symbol,
      pointsLost: Math.round(cost * 100),
      achievement: label === "great" || label === "brilliant",
    },
    afterEvalCp: -(126 - index * 14),
    moverIsWhite: position.stmIsWhite,
    isReviewedPlayer,
    wasNarrowWin: label === "great",
    threwNarrowWin: false,
  };
}

function reviewedGame(
  game: ParsedGame,
  mode: "moments" | "quiet",
  limit = game.positions.length,
): ReviewedGame {
  return {
    id: game.id,
    initialClock: game.initialClock,
    result: "win",
    positions: game.positions
      .slice(0, limit)
      .map((_, index) => fixturePosition(game, index, mode)),
  };
}

function legalCandidates(fen: string): Candidate[] {
  return new Chess(fen)
    .moves({ verbose: true })
    .slice(0, 20)
    .map((move, index) => {
      const uci = `${move.from}${move.to}${move.promotion ?? ""}`;
      return {
        uci,
        pv: [uci],
        evalCp: Math.max(-60, 40 - index * 5),
        isMate: false,
        rank: index + 1,
      };
    });
}

export function RenderedFixtureApp({ fixture }: { fixture: RenderedFixture }) {
  const [unlockPending, setUnlockPending] = useState(fixture === "unlock");
  const promotion = fixture === "promotion";
  const missing = fixture === "game-empty";
  const game = parsePgn(
    promotion
      ? PROMOTION_PGN
      : openingPgn({
          names: fixture === "game-long" ? "long" : undefined,
          short: fixture === "detail",
          clock: !missing,
        }),
  );
  const incomplete = fixture === "incomplete";
  const reviewed = promotion
    ? null
    : reviewedGame(game, missing ? "quiet" : "moments", incomplete ? 4 : undefined);
  if (fixture === "detail" && reviewed) {
    const move = reviewed.positions[2];
    move.mistakeRisk = 0.23;
    move.likelyMoves = [
      { san: "Nf3", uci: "g1f3", probability: 0.52 },
      { san: "Nc3", uci: "b1c3", probability: 0.31 },
      { san: "Bc4", uci: "f1c4", probability: 0.17 },
    ];
    move.afterForecast = {
      score: 0.71,
      outcome: { win: 0.67, draw: 0.08, loss: 0.25, flag: 0.02 },
    };
  }

  return (
    <div data-render-fixture={fixture}>
      {fixture === "unlock" ? (
        <button hidden data-render-unlock onClick={() => setUnlockPending(false)}>
          Finish analysis
        </button>
      ) : null}
      <ReviewWorkspace
        game={game}
        reviewed={reviewed}
        report={null}
        orientation="white"
        isComplete={!incomplete && !promotion}
        progress={incomplete || unlockPending
          ? { done: 4, total: game.positions.length + 1 }
          : null}
        site="lichess"
        trustBoardEventsForTesting
        analysisServices={{
          analyse: async (fen) => {
            await new Promise((resolve) => window.setTimeout(resolve, 40));
            if (fixture === "failed") throw new Error("Rendered engine failure");
            return legalCandidates(fen);
          },
        }}
        onBack={() => {}}
      />
    </div>
  );
}
