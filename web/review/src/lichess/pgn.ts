import { Chess } from "chess.js";

export interface GamePosition {
  /** 1-based index of the move played from this position. */
  ply: number;
  /** FEN *before* the move is played. */
  fen: string;
  san: string;
  uci: string;
  stmIsWhite: boolean;
  /** Seconds remaining, side-specific. Carried forward from the last known tag. */
  whiteClock: number | null;
  blackClock: number | null;
  /** Lichess's own eval, side-to-move view, if the PGN carried one. */
  lichessEvalCp: number | null;
}

export interface ParsedGame {
  id: string;
  white: string;
  black: string;
  whiteRating: number;
  blackRating: number;
  timeControl: string;
  /** Seconds on each clock at move one. */
  initialClock: number;
  result: string;
  positions: GamePosition[];
}

const HEADER_RE = /^\[(\w+)\s+"([^"]*)"\]$/;

function parseHeaders(pgn: string): Record<string, string> {
  const headers: Record<string, string> = {};
  for (const line of pgn.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed.startsWith("[")) continue;
    const match = HEADER_RE.exec(trimmed);
    if (match) headers[match[1]] = match[2];
  }
  return headers;
}

/**
 * The movetext, i.e. everything after the blank line that PGN requires between
 * the header block and the moves.
 *
 * Do not reach for `lastIndexOf("]")` here: `%clk` and `%eval` tags are themselves
 * bracketed, so the last `]` in a Lichess export sits inside the final move comment
 * and slicing from it discards every comment in the game. Lichess serves CRLF, so
 * newlines are normalised before the blank line is located.
 */
function movetextOf(pgn: string): string {
  const normalised = pgn.replace(/\r\n/g, "\n");
  const blankLine = normalised.search(/\n\s*\n/);
  return blankLine === -1 ? normalised : normalised.slice(blankLine);
}

/** "0:03:00" or "1:02:58.5" -> seconds. */
function clockToSeconds(text: string): number {
  const parts = text.split(":").map(Number);
  return parts.reduce((total, part) => total * 60 + part, 0);
}

/**
 * Lichess writes "180+2" for 3+2, and "-" for correspondence.
 * Falls back to 180s so a missing header cannot produce NaN clocks downstream.
 */
function initialClockFrom(timeControl: string): number {
  const base = Number(timeControl.split("+")[0]);
  return Number.isFinite(base) && base > 0 ? base : 180;
}

/**
 * "%eval 0.31" -> 31cp; "%eval #3" -> +10000; "%eval #-2" -> -10000.
 * Mate is mapped to the same magnitude the fitting pipeline used, and the model
 * clamps it to ±1000 anyway — the sign is what matters here.
 */
function parseEval(text: string): number {
  if (text.startsWith("#")) {
    return text.startsWith("#-") ? -10000 : 10000;
  }
  return Math.round(Number(text) * 100);
}

/** Last non-empty path segment of a URL, e.g. ".../game/live/123" -> "123". */
function lastPathSegment(url: string): string | null {
  const segments = url.split("/").filter(Boolean);
  return segments.length > 0 ? segments[segments.length - 1] : null;
}

/**
 * A stable per-game identifier.
 *
 * Lichess supplies `GameId` and a `Site` URL ending in the same id. chess.com's
 * `Site` is the bare string "Chess.com" and the identifying URL lives in `Link`,
 * so without that fallback every chess.com game would share one id — colliding
 * as a React key and making the report's "worst game" meaningless.
 */
function gameIdFrom(headers: Record<string, string>): string {
  if (headers.GameId) return headers.GameId;
  const site = headers.Site ?? "";
  if (site.includes("/")) return lastPathSegment(site) ?? "unknown";
  return lastPathSegment(headers.Link ?? "") ?? site ?? "unknown";
}

export function parsePgn(pgn: string): ParsedGame {
  const headers = parseHeaders(pgn);
  const declaredClock = initialClockFrom(headers.TimeControl ?? "");

  const chess = new Chess();
  chess.loadPgn(pgn);
  const history = chess.history({ verbose: true });

  // Comments hold the %clk and %eval tags, one comment per ply in Lichess exports.
  const comments = [...movetextOf(pgn).matchAll(/\{([^}]*)\}/g)].map((m) => m[1]);

  /**
   * A berserked player starts on half the clock with no increment, while the
   * TimeControl header still reports the full time. Trusting the header would
   * invent a large phantom clock tax on move one.
   *
   * The berserk flag is read from the header rather than inferred from the first
   * %clk tag. A side's first tag is their time *after* their first move, which is
   * below their starting time by however long they thought — indistinguishable
   * from a berserk by size alone, and seeding the running clock from it would
   * report a future reading at earlier plies.
   */
  const whiteStart = headers.WhiteBerserk === "true" ? declaredClock / 2 : declaredClock;
  const blackStart = headers.BlackBerserk === "true" ? declaredClock / 2 : declaredClock;
  const initialClock = Math.max(whiteStart, blackStart);

  let whiteClock = whiteStart;
  let blackClock = blackStart;

  const positions: GamePosition[] = history.map((move, index) => {
    const comment = comments[index] ?? "";
    const stmIsWhite = move.color === "w";

    const clkMatch = /\[%clk\s+([\d:.]+)\]/.exec(comment);
    if (clkMatch) {
      const seconds = clockToSeconds(clkMatch[1]);
      if (stmIsWhite) whiteClock = seconds;
      else blackClock = seconds;
    }

    const evalMatch = /\[%eval\s+(#?-?[\d.]+)\]/.exec(comment);

    return {
      ply: index + 1,
      fen: move.before,
      san: move.san,
      uci: `${move.from}${move.to}${move.promotion ?? ""}`,
      stmIsWhite,
      whiteClock,
      blackClock,
      lichessEvalCp: evalMatch ? parseEval(evalMatch[1]) : null,
    };
  });

  return {
    id: gameIdFrom(headers),
    white: headers.White ?? "?",
    black: headers.Black ?? "?",
    whiteRating: Number(headers.WhiteElo ?? 1500),
    blackRating: Number(headers.BlackElo ?? 1500),
    timeControl: headers.TimeControl ?? "",
    initialClock,
    result: headers.Result ?? "*",
    positions,
  };
}
