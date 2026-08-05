import { Board } from "@swindlefish/shared";
import type { MoveFrame } from "../review/timeline";

/** The initial position, shown when nothing is selected. */
const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

/**
 * The board for the displayed state.
 *
 * Selecting a move shows the position *after* it and highlights only the played
 * move. That highlight is a historical annotation, not a recommendation — the
 * product boundary ADR 017 draws (018 §4.2).
 */
export function BoardPane({
  frame,
  orientation,
}: {
  frame: MoveFrame | null;
  orientation: "white" | "black";
}) {
  const fen = frame?.fenAfter ?? START_FEN;
  const lastMove: [string, string] | undefined = frame
    ? [frame.uci.slice(0, 2), frame.uci.slice(2, 4)]
    : undefined;

  return (
    <div className="board-pane">
      <Board fen={fen} orientation={orientation} lastMove={lastMove} />
    </div>
  );
}
