import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { ReviewWorkspace } from "./ReviewWorkspace";

const PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/ws123456"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1800"]
[BlackElo "1700"]
[TimeControl "180+0"]

1. e4 { [%clk 0:02:55] } 1... e5 { [%clk 0:02:50] } 2. Nf3 { [%clk 0:02:45] } 1-0`;

/** Scholar's mate: a game that ends on the board rather than by agreement. */
const MATE_PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/mate1234"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1800"]
[BlackElo "1700"]
[TimeControl "180+0"]

1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0`;

function renderWorkspace(overrides = {}) {
  const game = parsePgn(PGN);
  return render(
    <ReviewWorkspace
      game={game}
      reviewed={null}
      report={null}
      orientation="white"
      isComplete
      progress={null}
      site="lichess"
      onBack={() => {}}
      {...overrides}
    />,
  );
}

describe("ReviewWorkspace", () => {
  it("renders both player strips", () => {
    renderWorkspace();
    expect(screen.getByText("Swindlefish")).toBeInTheDocument();
    expect(screen.getByText("Alice")).toBeInTheDocument();
    expect(screen.getByText("bob")).toBeInTheDocument();
  });

  it("keeps move time in the moves rail instead of the player strip", async () => {
    const { container } = renderWorkspace();
    expect(screen.queryByText("you")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    expect(screen.getByText("5.0s")).toBeInTheDocument();
    expect(container.querySelector(".player-spent")).toBeNull();
  });

  it("renders the complete score before any grade exists", () => {
    // Plan 018 §7: all SAN rows exist as soon as the PGN parses.
    renderWorkspace();
    expect(screen.getByRole("button", { name: /Nf3/ })).toBeInTheDocument();
  });

  it("keeps the score readable but locks move review while analysis runs", async () => {
    renderWorkspace({
      isComplete: false,
      progress: { done: 1, total: 3 },
    });

    expect(screen.getByText("Analyzing 1 / 3 positions")).toBeInTheDocument();
    expect(
      screen.getByText(/move review unlocks when all 3 positions are ready/i),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^e4/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Next move/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /flip board/i })).toBeEnabled();

    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("button", { name: /^e4/ })).not.toHaveAttribute(
      "aria-current",
    );
  });

  it("shows the same state whether selected by row or by transport", async () => {
    // Plan 018 §11: selecting by move row, transport, timeline, shortcut, or
    // notable control must produce the same board state.
    renderWorkspace();
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    expect(screen.getByRole("button", { name: /^e4/ })).toHaveAttribute(
      "aria-current",
      "true",
    );

    await userEvent.click(screen.getByRole("button", { name: /^Start/ }));
    await userEvent.click(screen.getByRole("button", { name: /^Next move/ }));
    expect(screen.getByRole("button", { name: /^e4/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("flips the board and the strips together", async () => {
    // Plan 018 §4.2: Flip Board reverses the board and player-strip order
    // together; the reviewed player is at the bottom by default.
    renderWorkspace();
    const stripNames = () =>
      screen
        .getAllByText(/^(Alice|bob)$/)
        .map((element) => element.textContent);
    expect(stripNames()[0]).toBe("bob");
    await userEvent.click(screen.getByRole("button", { name: /flip/i }));
    expect(stripNames()[0]).toBe("Alice");
  });

  it("states the evaluation for whichever side is at the bottom", async () => {
    // Plan 022 §1.1: the bar fills from the bottom edge, so flipping has to
    // invert both readings. Previously the fill stayed put while the board and
    // strips swapped, leaving the bar describing the player now at the top.
    const game = parsePgn(PGN);
    // Ply 1 is White's e4, and White is the reviewed player here, so the
    // readings are stated for White before the flip and for Black after it.
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [
        {
          ply: 1,
          input: {
            evalCp: 120,
            stmRating: 1800,
            oppRating: 1700,
            stmClock: 175,
            oppClock: 170,
          },
          graded: {
            cost: 0.05,
            scoreBefore: 0.6095636985442263,
            scoreAfter: 0.5595636985442263,
            label: "cheap" as const,
            k: null,
            candidateCount: 0,
            narrowNote: null,
          },
          afterEvalCp: -100,
          moverIsWhite: true,
          isReviewedPlayer: true,
          wasNarrowWin: false,
          threwNarrowWin: false,
        },
      ],
    };

    render(
      <ReviewWorkspace
        game={game}
        reviewed={reviewed}
        report={null}
        orientation="white"
        isComplete={false}
        progress={null}
        site="lichess"
        onBack={() => {}}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    const track = document.querySelector(".rail-track");
    expect(track).toHaveClass("is-white-bottom");

    // Scoped to the readings row: the player strips also render bare integers
    // for ratings, which a document-wide numeric query would pick up first.
    const readings = () =>
      Array.from(document.querySelectorAll(".rail-reading .num")).map((element) =>
        Number(element.textContent),
      );

    const before = readings();
    await userEvent.click(screen.getByRole("button", { name: /flip/i }));
    const after = readings();
    expect(track).toHaveClass("is-black-bottom");

    // Each reading is an expected score, so the flipped view is its complement.
    expect(after[0]).toBe(100 - before[0]);
    expect(after[1]).toBe(100 - before[1]);
  });

  it("reads the state after the selected move, not before it", async () => {
    // The board shows `fenAfter`, so the rail has to describe that same state.
    // Reading `input` instead described the position *before* the move, leaving
    // the bar a move behind the board.
    const game = parsePgn(PGN);
    // A large after-eval swing with a matching cost: e4 is graded here as
    // walking from +500 into a lost position, so before-state and after-state
    // readings cannot be confused for one another.
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [
        {
          ply: 1,
          input: {
            evalCp: 500,
            stmRating: 1800,
            oppRating: 1700,
            stmClock: 175,
            oppClock: 170,
          },
          graded: {
            cost: 0.5,
            scoreBefore: 0.8426431573578052,
            scoreAfter: 0.34264315735780515,
            label: "decisive" as const,
            k: null,
            candidateCount: 0,
            narrowNote: null,
          },
          // Stated from the opponent's side, as the engine reports it: after
          // this move the opponent is the one holding +500.
          afterEvalCp: 500,
          moverIsWhite: true,
          isReviewedPlayer: true,
          wasNarrowWin: false,
          threwNarrowWin: false,
        },
      ],
    };

    render(
      <ReviewWorkspace
        game={game}
        reviewed={reviewed}
        report={null}
        orientation="white"
        isComplete={false}
        progress={null}
        site="lichess"
        onBack={() => {}}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));

    const [practical, engine] = Array.from(
      document.querySelectorAll(".rail-reading .num"),
    ).map((element) => Number(element.textContent));

    // White is at the bottom and has just walked into a lost position, so both
    // readings must sit below even. Before the fix they reported the +500 that
    // White held *before* playing e4, i.e. both above even.
    expect(practical).toBeLessThan(50);
    expect(engine).toBeLessThan(50);
  });

  const readings = () =>
    Array.from(document.querySelectorAll(".rail-reading .num")).map(
      (element) => element.textContent,
    );

  it("shows the starting position as equal, not as unknown", () => {
    // Nothing is selected at the start, so both readings used to fall to "—".
    // The initial position is not unknown, it is even, and a bar that begins
    // blank looks broken rather than neutral.
    renderWorkspace();
    expect(readings()).toEqual(["50", "50"]);
  });

  it("shows a checkmate as decided, whatever the last search said", async () => {
    // Practically over: the engine's centipawn reading of a mated position is
    // beside the point, and 99 instead of 100 on the final move reads as a bug.
    const game = parsePgn(MATE_PGN);
    render(
      <ReviewWorkspace
        game={game}
        reviewed={null}
        report={null}
        orientation="white"
        isComplete={true}
        progress={null}
        site="lichess"
        onBack={() => {}}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /^Qxf7/ }));
    // White delivered mate and sits at the bottom, so both readings are White's.
    expect(readings()).toEqual(["100", "100"]);
    expect(screen.getByText("Won")).toBeInTheDocument();
    expect(screen.getByText("Lost")).toBeInTheDocument();
  });

  it("states how the game ended, not only that it ended", async () => {
    // The board view previously showed a bare "Won"/"Lost" derived from the
    // result token alone, while `pickerOutcome` already knew the method and was
    // never asked. Reading through it also keeps the picker and the workspace
    // from disagreeing about the same game.
    const game = parsePgn(MATE_PGN);
    render(
      <ReviewWorkspace
        game={game}
        reviewed={null}
        report={null}
        orientation="white"
        isComplete={true}
        progress={null}
        site="lichess"
        onBack={() => {}}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /^Qxf7/ }));
    expect(screen.getAllByText(/Checkmate/)).toHaveLength(2);
  });

  it("shows no result chip before the final position is reached", async () => {
    const game = parsePgn(MATE_PGN);
    render(
      <ReviewWorkspace
        game={game}
        reviewed={null}
        report={null}
        orientation="white"
        isComplete={true}
        progress={null}
        site="lichess"
        onBack={() => {}}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    expect(screen.queryByText("Won")).not.toBeInTheDocument();
    expect(screen.queryByText(/Checkmate/)).not.toBeInTheDocument();
  });

  it("shows one decided reading at checkmate, in rail and timeline alike", async () => {
    const game = parsePgn(MATE_PGN);
    render(
      <ReviewWorkspace
        game={game}
        reviewed={null}
        report={null}
        orientation="white"
        isComplete={true}
        progress={null}
        site="lichess"
        onBack={() => {}}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /End, End/i }));

    const timeline = screen.getByRole("group", {
      name: /practical score timeline/i,
    });
    const bars = within(timeline).getAllByRole("button");
    expect(bars[bars.length - 1]).toHaveStyle({ height: "100%" });
  });

  it("leaves a resignation showing its evaluation", async () => {
    // The opposite case, and the reason this is not driven by the result token
    // alone: "you resigned in a position that was still playable" is a verdict
    // this app makes, and snapping the bar to 100 would contradict it.
    const game = parsePgn(PGN);
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [
        {
          ply: 3,
          input: {
            evalCp: 60,
            stmRating: 1800,
            oppRating: 1700,
            stmClock: 165,
            oppClock: 170,
          },
          graded: {
            cost: 0.02,
            scoreBefore: 0.552495265619853,
            scoreAfter: 0.5324952656198529,
            label: "cheap" as const,
            k: null,
            candidateCount: 0,
            narrowNote: null,
          },
          afterEvalCp: -60,
          moverIsWhite: true,
          isReviewedPlayer: true,
          wasNarrowWin: false,
          threwNarrowWin: false,
        },
      ],
    };

    render(
      <ReviewWorkspace
        game={game}
        reviewed={reviewed}
        report={null}
        orientation="white"
        isComplete={true}
        progress={null}
        site="lichess"
        onBack={() => {}}
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /^Nf3/ }));
    // A near-level position given up on: nowhere near decided, so it must not
    // be shown as such even though the game's result is a win.
    const [practical, engine] = readings().map(Number);
    expect(practical).toBeLessThan(90);
    expect(engine).toBeLessThan(90);
  });
});
