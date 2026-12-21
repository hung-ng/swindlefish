import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Chess } from "chess.js";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { parsePgn } from "../lichess/pgn";
import { LABEL_COPY, type MoveLabel } from "../review/classification";
import type { ReviewedGame } from "../review/verdict";
import { ReviewWorkspace } from "./ReviewWorkspace";

const ground = vi.hoisted(() => ({
  config: null as any,
  latest: null as any,
  set: vi.fn(),
  destroy: vi.fn(),
}));
vi.mock("chessground", () => ({
  Chessground: vi.fn((_element, config) => {
    ground.config = config;
    ground.latest = config;
    return {
      set: (next: any) => {
        ground.latest = next;
        ground.set(next);
      },
      destroy: ground.destroy,
    };
  }),
}));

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
  const view = render(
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
  fireEvent.click(screen.getByRole("tab", { name: /moves/i }));
  return view;
}

function candidates(fen: string): Candidate[] {
  return new Chess(fen).moves({ verbose: true }).map((move, index) => {
    const uci = `${move.from}${move.to}${move.promotion ?? ""}`;
    return { uci, pv: [uci], evalCp: 30 - index, isMate: false, rank: index + 1 };
  });
}

function reviewedAtFirstMove(game: ReturnType<typeof parsePgn>, label: MoveLabel): ReviewedGame {
  const cost = label === "good" ? 0.01 : 0.25;
  return {
    id: game.id,
    initialClock: game.initialClock,
    result: "win",
    positions: [{
      ply: 1,
      input: {
        evalCp: 0,
        stmRating: 1800,
        oppRating: 1700,
        stmClock: 180,
        oppClock: 180,
      },
      graded: {
        cost,
        scoreBefore: 0.5,
        scoreAfter: 0.5 - cost,
        baseLabel: label,
        k: null,
        candidateCount: 0,
        narrowNote: null,
      },
      classification: {
        label,
        symbol: LABEL_COPY[label].symbol,
        pointsLost: Math.round(cost * 100),
        achievement: false,
      },
      afterEvalCp: 0,
      moverIsWhite: true,
      isReviewedPlayer: true,
      wasNarrowWin: false,
      threwNarrowWin: false,
    }],
  };
}

function renderAnalysisWorkspace(
  analyse: (fen: string) => Promise<Candidate[]>,
) {
  const game = parsePgn(PGN);
  return render(
    <ReviewWorkspace
      game={game}
      reviewed={null}
      report={null}
      orientation="white"
      isComplete={false}
      progress={null}
      site="lichess"
      analysisServices={{
        analyse,
      }}
      onBack={() => {}}
    />,
  );
}

describe("ReviewWorkspace", () => {
  beforeEach(() => {
    ground.config = null;
    ground.latest = null;
    ground.set.mockClear();
    ground.destroy.mockClear();
  });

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

  it.each([0, 2])("leaves both elapsed times around a missing tag blank in 3+%i", async (increment) => {
    const game = parsePgn(`[White "Alice"]
[Black "bob"]
[TimeControl "180+${increment}"]

1. e4 { [%clk 0:02:55] } e5 2. Nf3 { [%clk 0:02:51] } Nc6 { [%clk 0:02:50] }
3. Bb5 { [%clk 0:02:48] } a6 { [%clk 0:02:45] } *`);
    renderWorkspace({ game });
    const move = (san: string) => screen.getByRole("button", { name: new RegExp("^" + san) });
    expect(move("e5")).not.toHaveTextContent(/\d+\.\ds/);
    expect(move("Nc6")).not.toHaveTextContent(/\d+\.\ds/);
    expect(move("Nf3")).toHaveTextContent(`${4 + increment}.0s`);
    expect(move("a6")).toHaveTextContent(`${5 + increment}.0s`);

    await userEvent.click(move("e5"));
    expect(screen.getByLabelText("Clock for bob")).toHaveTextContent("Unknown");
    expect(screen.queryByText(/spent/)).toBeNull();
    await userEvent.click(move("Nf3"));
    expect(screen.getByLabelText("Clock for bob")).toHaveTextContent("Unknown");
    expect(screen.getByLabelText("Clock for Alice")).toHaveTextContent("2:51");
    await userEvent.click(move("Nc6"));
    expect(screen.getByLabelText("Clock for bob")).toHaveTextContent("2:50");
    expect(screen.queryByText(/spent/)).toBeNull();
  });

  it("keeps equal readings and true zero times in a fully tagged game", () => {
    renderWorkspace({ game: parsePgn(PGN.replace("0:02:55", "0:03:00")) });
    expect(screen.getByRole("button", { name: /^e4/ })).toHaveTextContent("0.0s");
  });

  it("keeps an unknown clock unknown in a variation and after returning to the game", async () => {
    const game = parsePgn(PGN.replace(" { [%clk 0:02:55] }", ""));
    renderWorkspace({ game, analysisServices: { analyse: async (fen: string) => candidates(fen) } });
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    act(() => ground.latest.movable.events.after("c7", "c5"));
    const back = await screen.findByRole("button", { name: "Return to game" });
    expect(screen.getByLabelText("Clock for Alice")).toHaveTextContent("Unknown");
    expect(screen.getByLabelText("Clock for bob")).toHaveTextContent("3:00");
    await userEvent.click(back);
    expect(screen.getByLabelText("Clock for Alice")).toHaveTextContent("Unknown");
  });

  it("explains missing readings when the starting time is known", async () => {
    const game = parsePgn(`[White "Alice"]
[Black "bob"]
[TimeControl "180+0"]

1. e4 *`);
    renderWorkspace({ game, reviewed: { ...reviewedAtFirstMove(game, "good"), initialClock: null } });
    await userEvent.click(screen.getByRole("tab", { name: "Game" }));
    expect(screen.getByText(/some moves have no recorded time/)).toBeVisible();
    expect(screen.queryByText(/starting time was not published/)).toBeNull();
  });

  it("lets the keyboard scroll the move explanation and reach the unobscured score", async () => {
    const user = userEvent.setup();
    renderWorkspace();
    const first = screen.getByRole("button", { name: /^e4/ });
    await user.click(first);
    const toggle = screen.getByRole("button", { name: "Why?" });
    toggle.focus();
    await user.keyboard(" ");
    await user.tab();
    const detail = screen.getByRole("region", { name: /why e4 changed/i });
    expect(detail).toHaveFocus();
    await user.keyboard("{End}{Home} ");
    expect(first).toHaveAttribute("aria-current", "true");
    expect(detail).toHaveFocus();
    await user.tab();
    expect(first).toHaveFocus();
    expect(detail).not.toBeInTheDocument();
  });

  it("renders the complete score before any grade exists", () => {
    // Plan 018 §7: all SAN rows exist as soon as the PGN parses.
    renderWorkspace();
    expect(screen.getByRole("button", { name: /Nf3/ })).toBeInTheDocument();
  });

  it("keeps the score visible but locks navigation and exploration while analysis runs", async () => {
    renderWorkspace({
      isComplete: false,
      progress: { done: 1, total: 3 },
    });

    expect(screen.getByText("Analyzing 1 / 3 positions")).toBeInTheDocument();
    expect(screen.getAllByLabelText("Analysis pending")).toHaveLength(3);
    expect(screen.queryByRole("tree")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Enter a move")).not.toBeInTheDocument();
    expect(screen.getByText(/Move review unlocks when all 3 positions are ready/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^e4/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /Next move/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /flip board/i })).toBeEnabled();
    expect(ground.config.viewOnly).toBe(true);
    expect(ground.config).not.toHaveProperty("movable");

    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("button", { name: /^e4/ })).not.toHaveAttribute("aria-current");
  });

  it("inserts temporary exploration directly after its historical anchor", async () => {
    const pending: Array<(value: Candidate[]) => void> = [];
    const fens: string[] = [];
    renderAnalysisWorkspace((fen) => {
      fens.push(fen);
      return new Promise((resolve) => pending.push(resolve));
    });

    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    act(() => ground.latest.movable.events.after("c7", "c5"));
    const scratch = await screen.findByRole("region", { name: "Temporary exploration" });
    const move = screen.getByRole("button", { name: /^c5/ });
    move.focus();
    expect(scratch).toHaveTextContent("Exploration from 1. e4");
    const gameScore = screen.getByRole("table", {
      name: /game score/i,
    }) as HTMLTableElement;
    const anchorRow = screen.getByRole("button", { name: /^e4/ }).closest("tr")!;
    const explorationRow = scratch.closest("tr")!;
    const topLevelRows = [...gameScore.tBodies[0].children];
    expect(gameScore).toContainElement(scratch);
    expect(topLevelRows.indexOf(explorationRow)).toBe(topLevelRows.indexOf(anchorRow) + 1);
    expect(explorationRow.nextElementSibling).toHaveTextContent("Nf3");
    await waitFor(() => expect(pending).toHaveLength(2));
    pending.forEach((resolve, index) => resolve(candidates(fens[index])));

    expect(await screen.findByText("c5 analysis ready")).toBeInTheDocument();
    expect(move).toHaveFocus();
  });

  it("advances through historical game moves when manual board moves match", async () => {
    const analyse = vi.fn(async (fen: string) => candidates(fen));
    renderAnalysisWorkspace(analyse);

    act(() => ground.latest.movable.events.after("e2", "e4"));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^e4/ })).toHaveAttribute(
        "aria-current",
        "true",
      );
    });

    act(() => ground.latest.movable.events.after("e7", "e5"));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^e5/ })).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    expect(screen.queryByRole("region", { name: "Temporary exploration" })).not.toBeInTheDocument();
    expect(analyse).not.toHaveBeenCalled();
  });

  it("clears the entire exploration line with Start", async () => {
    renderAnalysisWorkspace(async (fen) => candidates(fen));
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    act(() => ground.latest.movable.events.after("c7", "c5"));
    act(() => ground.latest.movable.events.after("g1", "f3"));
    await screen.findByRole("region", { name: "Temporary exploration" });

    await userEvent.click(screen.getByRole("button", { name: /^Start/ }));

    expect(screen.queryByRole("region", { name: "Temporary exploration" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^e4/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("extends one scratch line and truncates its future after stepping back", async () => {
    renderAnalysisWorkspace(async (fen) => candidates(fen));
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    act(() => ground.latest.movable.events.after("c7", "c5"));
    act(() => ground.latest.movable.events.after("g1", "f3"));
    const scratch = await screen.findByRole("region", { name: "Temporary exploration" });
    expect(within(scratch).getByRole("button", { name: /^Nf3/ })).toBeInTheDocument();

    fireEvent.keyDown(document.body, { key: "ArrowLeft" });
    act(() => ground.latest.movable.events.after("g1", "h3"));

    expect(screen.getByRole("button", { name: /^Nh3/ })).toBeInTheDocument();
    expect(within(scratch).queryByRole("button", { name: /^Nf3/ })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Temporary exploration" }).querySelectorAll("tbody tr"))
      .toHaveLength(2);
  });

  it("returns from scratch to its exact historical anchor", async () => {
    renderAnalysisWorkspace(async (fen) => candidates(fen));
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    act(() => ground.latest.movable.events.after("c7", "c5"));
    const scratch = await screen.findByRole("region", { name: "Temporary exploration" });
    const returnButton = screen.getByRole("button", { name: "Return to game" });
    expect(scratch.closest(".review-rail")).toHaveClass("is-exploring");
    expect(returnButton.closest(".scratch-return-dock")).not.toBeNull();
    expect(within(scratch).queryByRole("button", { name: "Return to game" }))
      .not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /previous swing/i }))
      .not.toBeInTheDocument();
    returnButton.focus();
    await userEvent.click(returnButton);

    await waitFor(() => {
      const anchor = screen.getByRole("button", { name: /^e4/ });
      expect(anchor).toHaveAttribute("aria-current", "true");
      expect(anchor).toHaveFocus();
    });
    expect(screen.getByRole("button", { name: /^e5/ })).not.toHaveAttribute("aria-current");
    expect(screen.queryByRole("region", { name: "Temporary exploration" })).not.toBeInTheDocument();
    expect(document.querySelector(".review-rail")).not.toHaveClass("is-exploring");
    expect(screen.getByRole("button", { name: /previous swing/i })).toBeInTheDocument();
  });

  it("discards scratch when a historical move is selected", async () => {
    renderAnalysisWorkspace(async (fen) => candidates(fen));
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    act(() => ground.latest.movable.events.after("c7", "c5"));
    await screen.findByRole("region", { name: "Temporary exploration" });

    await userEvent.click(screen.getByRole("button", { name: /^e5/ }));

    expect(screen.queryByRole("region", { name: "Temporary exploration" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^e5/ })).toHaveAttribute("aria-current", "true");
  });

  it("discards scratch and makes the board view-only when analysis starts", async () => {
    const game = parsePgn(PGN);
    const props = {
      game,
      reviewed: null,
      report: null,
      orientation: "white" as const,
      isComplete: false,
      site: "lichess" as const,
      analysisServices: { analyse: async (fen: string) => candidates(fen) },
      onBack: () => {},
    };
    const { rerender } = render(<ReviewWorkspace {...props} progress={null} />);
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    act(() => ground.latest.movable.events.after("c7", "c5"));
    await screen.findByRole("region", { name: "Temporary exploration" });

    rerender(
      <ReviewWorkspace {...props} progress={{ done: 1, total: 3 }} />,
    );

    await waitFor(() => {
      expect(screen.queryByRole("region", { name: "Temporary exploration" }))
        .not.toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^e4/ })).toBeDisabled();
    expect(screen.getByRole("group", { name: "Chess position" }))
      .not.toHaveAttribute("tabindex");
    expect(ground.latest.viewOnly).toBe(true);
  });

  it("routes only visible historical annotations to the board", async () => {
    const game = parsePgn(PGN);
    const props = {
      game,
      report: null,
      orientation: "white" as const,
      isComplete: false,
      progress: null,
      site: "lichess" as const,
      onBack: () => {},
    };
    const { rerender } = render(
      <ReviewWorkspace {...props} reviewed={reviewedAtFirstMove(game, "blunder")} />,
    );
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    expect(ground.latest.drawable.autoShapes).toContainEqual({
      orig: "e4",
      label: { text: "??", fill: "#f1a49e" },
    });

    rerender(<ReviewWorkspace {...props} reviewed={reviewedAtFirstMove(game, "good")} />);
    expect(ground.latest.drawable.autoShapes).toEqual([]);
  });

  it("offers one retry action when scratch analysis fails", async () => {
    let attempt = 0;
    renderAnalysisWorkspace(async (fen) => {
      attempt += 1;
      if (attempt <= 2) throw new Error("worker stopped");
      return candidates(fen);
    });
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    act(() => ground.latest.movable.events.after("c7", "c5"));
    const retry = await screen.findByRole("button", { name: "Retry analysis" });
    expect(screen.getAllByRole("button", { name: "Retry analysis" })).toHaveLength(1);
    await userEvent.click(retry);
    const move = screen.getByRole("button", { name: /^c5/ });
    await waitFor(() => expect(move).toHaveFocus());
  });

  it("opens the four-piece promotion chooser from board exploration", async () => {
    const base = parsePgn(PGN);
    const game = {
      ...base,
      id: "promotion-workspace",
      positions: [{
        ...base.positions[0],
        fen: "8/P7/8/8/8/8/7k/K7 w - - 0 1",
      }],
    };
    render(
      <ReviewWorkspace
        game={game}
        reviewed={null}
        report={null}
        orientation="white"
        isComplete={false}
        progress={null}
        site="lichess"
        analysisServices={{
          analyse: async (fen) => candidates(fen),
        }}
        onBack={() => {}}
      />,
    );

    act(() => ground.latest.movable.events.after("a7", "a8"));

    expect(await screen.findByRole("dialog", { name: /choose promotion/i })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Promote to/ })).toHaveLength(4);
  });

  it("backs destructively out of exploration, then resumes game navigation", async () => {
    renderAnalysisWorkspace(async (fen) => candidates(fen));
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    act(() => ground.latest.movable.events.after("c7", "c5"));
    act(() => ground.latest.movable.events.after("g1", "f3"));
    const scratch = await screen.findByRole("region", { name: "Temporary exploration" });
    expect(within(scratch).getByRole("button", { name: /^Nf3/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Next move/ })).toBeDisabled();

    fireEvent.keyDown(document.body, { key: "ArrowLeft" });

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^c5/ })).toHaveAttribute("aria-current", "true");
    });
    expect(within(scratch).queryByRole("button", { name: /^Nf3/ })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Temporary exploration" })).toBeInTheDocument();

    fireEvent.keyDown(document.body, { key: "ArrowLeft" });

    await waitFor(() => {
      expect(screen.queryByRole("region", { name: "Temporary exploration" })).not.toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /^e4/ })).toHaveAttribute(
      "aria-current",
      "true",
    );

    fireEvent.keyDown(document.body, { key: "ArrowRight" });

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /^e5/ })).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
  });

  it("shows the same state whether selected by row or by transport", async () => {
    // Plan 018 §11: selecting by move row, transport, shortcut, or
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
            baseLabel: "good" as const,
            k: null,
            candidateCount: 0,
            narrowNote: null,
          },
          classification: {
            label: "good" as const,
            symbol: null,
            pointsLost: 5,
            achievement: false,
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
            baseLabel: "blunder" as const,
            k: null,
            candidateCount: 0,
            narrowNote: null,
          },
          classification: {
            label: "blunder" as const,
            symbol: "??" as const,
            pointsLost: 50,
            achievement: false,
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
    await userEvent.click(screen.getByRole("tab", { name: /moves/i }));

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
    await userEvent.click(screen.getByRole("tab", { name: /moves/i }));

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
    await userEvent.click(screen.getByRole("tab", { name: /moves/i }));

    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    expect(screen.queryByText("Won")).not.toBeInTheDocument();
    expect(screen.queryByText(/Checkmate/)).not.toBeInTheDocument();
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
            baseLabel: "good" as const,
            k: null,
            candidateCount: 0,
            narrowNote: null,
          },
          classification: {
            label: "good" as const,
            symbol: null,
            pointsLost: 2,
            achievement: false,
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
    await userEvent.click(screen.getByRole("tab", { name: /moves/i }));

    await userEvent.click(screen.getByRole("button", { name: /^Nf3/ }));
    // A near-level position given up on: nowhere near decided, so it must not
    // be shown as such even though the game's result is a win.
    const [practical, engine] = readings().map(Number);
    expect(practical).toBeLessThan(90);
    expect(engine).toBeLessThan(90);
  });
});
