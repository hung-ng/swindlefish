import { describe, expect, it } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { BRILLIANT_AUDIT, BRILLIANT_ENABLED } from "./brilliantGate";
import {
  LABEL_COPY,
  annotationFor,
  baseLabelFor,
  classifyMove,
} from "./classification";

const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

function candidate(uci: string, evalCp: number, rank: number): Candidate {
  return { uci, pv: [uci], evalCp, isMate: false, rank };
}

describe("baseLabelFor", () => {
  it.each([
    [0, "good"],
    [0.02, "good"],
    [0.05, "good"],
    [0.050001, "inaccuracy"],
    [0.1, "inaccuracy"],
    [0.100001, "mistake"],
    [0.249999, "mistake"],
    [0.25, "blunder"],
  ] as const)("maps %s to %s", (cost, expected) => {
    expect(baseLabelFor(cost)).toBe(expected);
  });

  it("uses sparse, glyph-first annotations", () => {
    expect(LABEL_COPY.brilliant.symbol).toBe("!!");
    expect(LABEL_COPY.great.symbol).toBe("!");
    expect(LABEL_COPY.best.symbol).toBe("★");
    expect(LABEL_COPY.good.symbol).toBeNull();
    expect(LABEL_COPY.inaccuracy.symbol).toBe("?!");
    expect(LABEL_COPY.mistake.symbol).toBe("?");
    expect(LABEL_COPY.blunder.symbol).toBe("??");

    expect(
      annotationFor({
        label: "good",
        symbol: null,
        pointsLost: 2,
        achievement: false,
      }),
    ).toBeNull();
    expect(
      annotationFor({
        label: "mistake",
        symbol: "?",
        pointsLost: 14,
        achievement: false,
      }),
    ).toEqual({ symbol: "?", tone: "negative" });
  });
});

describe("classifyMove", () => {
  const sacrificeFen = "8/8/8/8/6k1/5p2/4Q3/4K3 w - - 0 1";

  it("awards Brilliant only when the engine reply accepts the sacrifice", () => {
    const accepted = candidate("e2f3", 400, 1);
    accepted.pv = ["e2f3", "g4f3"];
    expect(
      classifyMove({
        cost: 0.01,
        scoreBefore: 0.7,
        scoreAfter: 0.69,
        playedUci: "e2f3",
        beforeFen: sacrificeFen,
        candidates: [accepted],
        candidateEvidence: "full",
        scope: "reviewed-game",
        brilliantEnabled: true,
      })?.label,
    ).toBe("brilliant");

    const declined = { ...accepted, pv: ["e2f3", "g4h4"] };
    expect(
      classifyMove({
        cost: 0.01,
        scoreBefore: 0.7,
        scoreAfter: 0.69,
        playedUci: "e2f3",
        beforeFen: sacrificeFen,
        candidates: [declined],
        candidateEvidence: "full",
        scope: "reviewed-game",
        brilliantEnabled: true,
      })?.label,
    ).not.toBe("brilliant");
  });

  it("prefers Great Find to Best", () => {
    const candidates = [
      candidate("e2e4", 400, 1),
      candidate("d2d4", 100, 2),
      candidate("g1f3", 80, 3),
    ];
    expect(
      classifyMove({
        cost: 0.01,
        scoreBefore: 0.75,
        scoreAfter: 0.74,
        playedUci: "e2e4",
        beforeFen: START_FEN,
        candidates,
        candidateEvidence: "full",
        scope: "reviewed-game",
        brilliantEnabled: false,
      })?.label,
    ).toBe("great");
  });

  it("withholds a positive label while candidate evidence is pending", () => {
    expect(
      classifyMove({
        cost: 0.01,
        scoreBefore: 0.55,
        scoreAfter: 0.54,
        playedUci: "e2e4",
        beforeFen: START_FEN,
        candidates: null,
        candidateEvidence: "pending",
        scope: "reviewed-game",
        brilliantEnabled: false,
      }),
    ).toBeNull();
  });

  it("awards Best on an exact promotion-aware UCI match", () => {
    expect(
      classifyMove({
        cost: 0,
        scoreBefore: 0.6,
        scoreAfter: 0.6,
        playedUci: "a7a8q",
        beforeFen: "8/P7/8/8/8/8/7k/K7 w - - 0 1",
        candidates: [candidate("a7a8q", 200, 1)],
        candidateEvidence: "best-only",
        scope: "opponent-game",
        brilliantEnabled: false,
      })?.label,
    ).toBe("best");
  });

  it("never awards an achievement to a scratch move", () => {
    const candidates = [candidate("e2e4", 400, 1)];
    expect(
      classifyMove({
        cost: 0,
        scoreBefore: 0.7,
        scoreAfter: 0.7,
        playedUci: "e2e4",
        beforeFen: START_FEN,
        candidates,
        candidateEvidence: "full",
        scope: "scratch",
        brilliantEnabled: true,
      })?.label,
    ).toBe("best");
  });

  it("keeps the generated release switch consistent with both audit gates", () => {
    expect(BRILLIANT_ENABLED).toBe(
      BRILLIANT_AUDIT.auditValid &&
        BRILLIANT_AUDIT.frequencyPassed &&
        BRILLIANT_AUDIT.precisionPassed,
    );
    const precisionStatus = String(BRILLIANT_AUDIT.precisionStatus);
    expect(["pass", "fail", "inconclusive"]).toContain(precisionStatus);
    if (precisionStatus === "inconclusive") {
      expect(BRILLIANT_ENABLED).toBe(false);
    }
  });
});
