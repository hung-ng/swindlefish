/** Piece values in pawns. Kings are never captured, so they are absent. */
const VALUES = { q: 9, r: 5, b: 3, n: 3, p: 1 } as const;

/** How many of each piece a side starts with. */
const INITIAL = { q: 1, r: 2, b: 2, n: 2, p: 8 } as const;

export type PieceKind = keyof typeof VALUES;

export type PieceCounts = Record<PieceKind, number>;

export interface MaterialState {
  /** Black pieces no longer on the board — what White has captured. */
  capturedByWhite: PieceCounts;
  capturedByBlack: PieceCounts;
  /** Material lead in pawns, positive when White is ahead. */
  advantage: number;
}

const KINDS: PieceKind[] = ["q", "r", "b", "n", "p"];

function emptyCounts(): PieceCounts {
  return { q: 0, r: 0, b: 0, n: 0, p: 0 };
}

/**
 * Captured material and material advantage, read from the board itself.
 *
 * Counted from what is present rather than by replaying captures, so it is
 * correct for any position the user navigates to without keeping a running
 * tally. Promotion means a side can hold *more* than its initial count of a
 * piece, which would otherwise show as a negative capture — clamped at zero,
 * since "White has captured -1 queens" is worse than silent about a rarity.
 */
export function materialFrom(fen: string): MaterialState {
  const board = fen.split(" ")[0] ?? "";
  const white = emptyCounts();
  const black = emptyCounts();

  for (const character of board) {
    const kind = character.toLowerCase() as PieceKind;
    if (!KINDS.includes(kind)) continue;
    if (character === character.toUpperCase()) white[kind] += 1;
    else black[kind] += 1;
  }

  const capturedByWhite = emptyCounts();
  const capturedByBlack = emptyCounts();
  let advantage = 0;

  for (const kind of KINDS) {
    capturedByWhite[kind] = Math.max(0, INITIAL[kind] - black[kind]);
    capturedByBlack[kind] = Math.max(0, INITIAL[kind] - white[kind]);
    advantage += (white[kind] - black[kind]) * VALUES[kind];
  }

  return { capturedByWhite, capturedByBlack, advantage };
}
