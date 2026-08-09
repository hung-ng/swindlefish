/** The colour whose expected score a model input describes. */
export type Side = "w" | "b";

export interface ScoreBounds {
  lo: number;
  hi: number;
}

type PieceKind = "p" | "n" | "b" | "r" | "q";
type PieceCounts = Record<PieceKind, number>;

interface MaterialPosition {
  bySide: Record<Side, PieceCounts>;
  bishopColours: number[];
}

function emptyCounts(): PieceCounts {
  return { p: 0, n: 0, b: 0, r: 0, q: 0 };
}

/**
 * Parse only the FEN board field needed by the material proof.
 *
 * Invalid input fails open: callers retain the unbounded fitted score rather
 * than risking a rules-invalid clamp from a malformed position.
 */
function materialFromFen(fen: string): MaterialPosition | null {
  const board = fen.trim().split(/\s+/)[0];
  const ranks = board?.split("/");
  if (!ranks || ranks.length !== 8) return null;

  const material: MaterialPosition = {
    bySide: { w: emptyCounts(), b: emptyCounts() },
    bishopColours: [],
  };

  for (let rank = 0; rank < ranks.length; rank += 1) {
    let file = 0;
    for (const character of ranks[rank]) {
      if (/^[1-8]$/.test(character)) {
        file += Number(character);
        continue;
      }
      if (file >= 8 || !/^[prnbqk]$/i.test(character)) return null;

      const kind = character.toLowerCase();
      if (kind !== "k") {
        const side: Side = character === character.toUpperCase() ? "w" : "b";
        material.bySide[side][kind as PieceKind] += 1;
        if (kind === "b") material.bishopColours.push((rank + file) % 2);
      }
      file += 1;
    }
    if (file !== 8) return null;
  }

  return material;
}

function canMateFromMaterial(material: MaterialPosition, side: Side): boolean {
  const own = material.bySide[side];
  const opponent = material.bySide[side === "w" ? "b" : "w"];

  if (own.p > 0 || own.r > 0 || own.q > 0) return true;

  if (own.n > 0) {
    if (own.n > 1 || own.b > 0) return true;
    // A queen cannot supply the blocking square a lone knight needs. Any other
    // enemy non-king material can make a cooperative mating position possible.
    return opponent.p + opponent.n + opponent.b + opponent.r > 0;
  }

  if (own.b > 0) {
    const pawnOrKnightRemains =
      own.p + own.n + opponent.p + opponent.n > 0;
    if (pawnOrKnightRemains) return true;

    const firstColour = material.bishopColours[0];
    return material.bishopColours.some((colour) => colour !== firstColour);
  }

  return false;
}

/**
 * Whether `side` can reach any legal mating position, even with cooperation.
 *
 * This is deliberately conservative and material-only. A `true` result may
 * retain the curve in a fortress, but `false` is reserved for material that
 * proves mate impossible. The logic mirrors python-chess's documented
 * per-colour insufficient-material guarantee.
 */
export function canMate(fen: string, side: Side): boolean {
  const material = materialFromFen(fen);
  return material ? canMateFromMaterial(material, side) : true;
}

/** Rules-derived expected-score interval for `side` in this position. */
export function scoreBounds(fen: string, side: Side): ScoreBounds {
  const material = materialFromFen(fen);
  if (!material) return { lo: 0, hi: 1 };

  const opponent: Side = side === "w" ? "b" : "w";
  return {
    lo: canMateFromMaterial(material, opponent) ? 0 : 0.5,
    hi: canMateFromMaterial(material, side) ? 1 : 0.5,
  };
}
