import { Chess } from "chess.js";

export interface GamePosition {
  /** 1-based index of the move played from this position. */
  ply: number;
  /** FEN *before* the move is played. */
  fen: string;
  /** FEN *after* the move is played — the state the move produced. */
  fenAfter: string;
  san: string;
  uci: string;
  stmIsWhite: boolean;
  /**
   * Seconds remaining *before* the move, side-specific, carried forward from the
   * last known tag. The mover's own reading here is what they had while
   * choosing — see `whiteClockAfter` for the post-move value.
   */
  whiteClock: number | null;
  blackClock: number | null;
  /** Seconds remaining *after* the move. The `%clk` tag's own reading. */
  whiteClockAfter: number | null;
  blackClockAfter: number | null;
  /** Lichess's own eval, White's point of view, attached to `fenAfter`. */
  lichessEvalCp: number | null;
  mateMoves?: number;
}

/**
 * How the game finished, as far as the export lets us tell.
 *
 * The evaluation bar reads the final position from this. `checkmate` and
 * `timeout` are *practically over* — nothing the loser could still play matters,
 * so the bar shows the result rather than an evaluation. A `resignation` is not:
 * the position it was given up in is exactly the evidence behind the "resigned
 * while still playable" verdict, so its evaluation survives.
 */
export type GameEnding =
  | "checkmate"
  | "stalemate"
  | "insufficient-material"
  | "repetition"
  | "fifty-move"
  | "agreement"
  | "timeout"
  | "resignation"
  | "draw"
  | "unknown";

export interface ParsedGame {
  sourceSite?: "lichess" | "chesscom";
  archiveRatings?: "estimated" | "published";
  id: string;
  white: string;
  black: string;
  /** Null when the PGN carried no Elo header. Never a fabricated default. */
  whiteRating: number | null;
  blackRating: number | null;
  /** Null when the PGN carried no TimeControl header. */
  timeControl: string | null;
  /**
   * The larger actual move-one clock, or null when TimeControl was absent or
   * unparseable. Use `initialClockForSide` for player-specific comparisons: a
   * Lichess berserk can make the two starting clocks differ.
   */
  initialClock: number | null;
  /**
   * Seconds added on move completion, or null when TimeControl was absent or
   * unparseable. Time *spent* on a move is `before - after + increment`; a
   * plain delta understates every move on an increment game.
   *
   * Zero and null are different answers: 3+0 has a known increment of zero,
   * while a missing header means the figure cannot be computed at all, and
   * plan 018 §4.2 forbids rendering the second as if it were the first.
   */
  increment: number | null;
  result: string;
  /** How the game finished — board-terminal states first, then the header. */
  ending: GameEnding;
  /**
   * When the game was played, epoch milliseconds, or null when the export
   * carried no usable date.
   *
   * Never `Date.now()`: a game stamped with the moment it was parsed would sort
   * and read as if it had just been played, which is the same class of error as
   * a fabricated 1500 rating (018 §4.2).
   */
  playedAt: number | null;
  positions: GamePosition[];
  /**
   * True when every move carried a `%clk` tag. Without tags the clocks above are
   * the TimeControl base carried forward, which reads as no time spent on any
   * move. Absent (hand-built games) means not known to be tagged.
   */
  clockTagged?: boolean;
}

/** The actual move-one clock for one side, including a Lichess berserk. */
export function initialClockForSide(
  game: ParsedGame,
  playerIsWhite: boolean,
): number | null {
  const first = game.positions[0];
  if (!first) return game.initialClock;
  return playerIsWhite ? first.whiteClock : first.blackClock;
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

/** Lichess may put a draw offer and a clock in adjacent comments.
 * chess.js expects one comment per move. Leave header values alone.
 */
function joinMoveComments(pgn: string): string {
  const text = pgn.replace(/\r\n/g, "\n");
  const split = text.search(/\n\s*\n/);
  const start = split < 0 ? 0 : split;
  return text.slice(0, start) + text.slice(start).replace(/}\s*{/g, " ");
}

/** "0:03:00" or "1:02:58.5" -> seconds. */
function clockToSeconds(text: string): number {
  const parts = text.split(":").map(Number);
  return parts.reduce((total, part) => total * 60 + part, 0);
}

/** Keep zero when the increment supplies all the time, as in 0+1. */
export function baseSecondsFrom(timeControl: string | null | undefined): number | null {
  if (!timeControl) return null;
  const parts = timeControl.split("+");
  if (parts.length > 2 || !parts[0].trim()) return null;
  const base = Number(parts[0]);
  if (base === 0 && (incrementFrom(timeControl) ?? 0) > 0) return 0;
  return Number.isFinite(base) && base > 0 ? base : null;
}

/**
 * "180" -> 0, "180+2" -> 2, "180+0" -> 0, "-" or absent -> null.
 *
 * A valid bare base declares a zero-increment clock. Missing or unparseable
 * values stay unknown rather than being presented as a real increment.
 */
export function incrementFrom(timeControl: string): number | null {
  const parts = timeControl.split("+");
  if (parts.length === 1) {
    const base = Number(parts[0]);
    return Number.isFinite(base) && base > 0 ? 0 : null;
  }
  if (parts.length !== 2) return null;
  const inc = Number(parts[1]);
  return Number.isFinite(inc) && inc >= 0 ? inc : null;
}

/** A numeric header, or null when absent or non-numeric. */
function numericHeader(value: string | undefined): number | null {
  if (value === undefined) return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

/**
 * When the game was played, from the export's own headers.
 *
 * Lichess writes `UTCDate` and `UTCTime`; chess.com writes `UTCDate` with
 * `EndTime`, and `EndDate`/`EndTime` for the finish. The date alone is enough to
 * place a game in a list, so the time is optional and a date-only game resolves
 * to midnight UTC rather than being discarded.
 *
 * Both header sets are UTC, hence the explicit `Z` — parsing "2026.07.17" as a
 * local date would shift a game across a day boundary for anyone west of GMT.
 */
function playedAtFrom(headers: Record<string, string>): number | null {
  const date = headers.UTCDate ?? headers.Date;
  if (date === undefined) return null;

  const match = /^(\d{4})[.-](\d{2})[.-](\d{2})$/.exec(date.trim());
  if (!match) return null;

  const time = headers.UTCTime ?? headers.EndTime ?? "00:00:00";
  const clock = /^(\d{2}):(\d{2}):(\d{2})/.exec(time.trim());
  const [hours, minutes, seconds] = clock
    ? [clock[1], clock[2], clock[3]]
    : ["00", "00", "00"];

  const parsed = Date.parse(
    `${match[1]}-${match[2]}-${match[3]}T${hours}:${minutes}:${seconds}Z`,
  );
  return Number.isFinite(parsed) ? parsed : null;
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

/**
 * Classify the finish, preferring the board over the header.
 *
 * A mated position is mate whatever `Termination` claims, so the board is asked
 * first. Only what the board cannot show — a fallen flag, a resignation — is read
 * from the header, and the two sites word that differently: Lichess writes
 * "Time forfeit", chess.com writes "<player> won on time". Anything else decisive
 * is treated as a resignation, which is the conservative reading: it keeps the
 * final evaluation on screen rather than overwriting it with a result.
 */
function endingOf(chess: Chess, headers: Record<string, string>): GameEnding {
  if (chess.isCheckmate()) return "checkmate";
  if (chess.isStalemate()) return "stalemate";
  if (chess.isInsufficientMaterial()) return "insufficient-material";
  if (chess.isThreefoldRepetition()) return "repetition";
  if (chess.isDrawByFiftyMoves()) return "fifty-move";

  const result = headers.Result ?? "*";
  if (result === "*") return "unknown";

  const termination = (headers.Termination ?? "").toLowerCase();
  if (termination.includes("time forfeit") || termination.includes("on time")) {
    return "timeout";
  }

  if (termination.includes("agreement")) return "agreement";

  // Some exports state only "Normal" for a draw. The board-derived reasons
  // above are certain; when neither board nor header proves why, keep it generic
  // rather than guessing that the players agreed.
  if (result === "1/2-1/2") return "draw";
  return "resignation";
}

export function parsePgn(pgn: string): ParsedGame {
  const headers = parseHeaders(pgn);
  const declaredClock = baseSecondsFrom(headers.TimeControl);

  const chess = new Chess();
  chess.loadPgn(joinMoveComments(pgn));
  const history = chess.history({ verbose: true });

  // A missing comment must never shift later timestamps onto earlier moves.
  const comments = new Map(chess.getComments().map(({ fen, comment }) => [fen, comment]));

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
  const whiteStart =
    declaredClock === null
      ? null
      : headers.WhiteBerserk === "true"
        ? declaredClock / 2
        : declaredClock;
  const blackStart =
    declaredClock === null
      ? null
      : headers.BlackBerserk === "true"
        ? declaredClock / 2
        : declaredClock;
  const initialClock =
    whiteStart === null || blackStart === null ? null : Math.max(whiteStart, blackStart);

  // A berserked side plays with no increment at all, while the header still
  // advertises one. Either side having berserked makes the header's increment
  // wrong for that side; reporting zero is the safe reading, and it matches
  // how the halved base clock is already handled above.
  const berserked =
    headers.WhiteBerserk === "true" || headers.BlackBerserk === "true";
  const declaredIncrement = incrementFrom(headers.TimeControl ?? "");
  const increment = berserked ? 0 : declaredIncrement;

  let whiteClock: number | null = whiteStart;
  let blackClock: number | null = blackStart;
  let clockTagged = history.length > 0;

  const positions: GamePosition[] = history.map((move, index) => {
    const comment = comments.get(move.after) ?? "";
    const stmIsWhite = move.color === "w";

    // Captured before the tag is applied. A `%clk` written after the SAN move
    // reports the state the move produced, so reading it into the frame first
    // would hand the mover a clock they did not yet have (018 §7.1).
    const whiteBefore = whiteClock;
    const blackBefore = blackClock;

    const clkMatch = /\[%clk\s+([\d:.]+)\]/.exec(comment);
    if (clkMatch) {
      const seconds = clockToSeconds(clkMatch[1]);
      if (stmIsWhite) whiteClock = seconds;
      else blackClock = seconds;
    } else {
      clockTagged = false;
    }

    const evalMatch = /\[%eval\s+(#?-?[\d.]+)\]/.exec(comment);

    return {
      ply: index + 1,
      fen: move.before,
      fenAfter: move.after,
      san: move.san,
      uci: `${move.from}${move.to}${move.promotion ?? ""}`,
      stmIsWhite,
      whiteClock: whiteBefore,
      blackClock: blackBefore,
      whiteClockAfter: whiteClock,
      blackClockAfter: blackClock,
      ...(evalMatch?.[1].startsWith("#") ? { mateMoves: Math.abs(Number(evalMatch[1].slice(1))) } : {}),
      lichessEvalCp: evalMatch ? parseEval(evalMatch[1]) : null,
    };
  });

  return {
    ...(/chess\.com/i.test(headers.Site ?? "") || /chess\.com/i.test(headers.Link ?? "")
      ? { sourceSite: "chesscom" as const } : {}),
    id: gameIdFrom(headers),
    white: headers.White ?? "?",
    black: headers.Black ?? "?",
    whiteRating: numericHeader(headers.WhiteElo),
    blackRating: numericHeader(headers.BlackElo),
    timeControl: headers.TimeControl ?? null,
    initialClock,
    increment,
    result: headers.Result ?? "*",
    // `loadPgn` leaves the instance on the final position, and `positions` above
    // is built from the history rather than by replaying, so it is still there.
    ending: endingOf(chess, headers),
    playedAt: playedAtFrom(headers),
    positions,
    clockTagged,
  };
}
