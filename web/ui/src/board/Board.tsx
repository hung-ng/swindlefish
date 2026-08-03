import { Chessground } from "chessground";
import type { Api as ChessgroundApi } from "chessground/api";
import type { Key } from "chessground/types";
import { useEffect, useRef } from "react";
import "chessground/assets/chessground.base.css";
import "chessground/assets/chessground.brown.css";
import "chessground/assets/chessground.cburnett.css";

interface BoardProps {
  fen: string;
  orientation?: "white" | "black";
  lastMove?: [string, string];
  previewMove?: string;
}

export function Board({ fen, orientation = "white", lastMove, previewMove }: BoardProps) {
  const element = useRef<HTMLDivElement>(null);
  const ground = useRef<ChessgroundApi | null>(null);

  useEffect(() => {
    if (!element.current) return undefined;
    ground.current = Chessground(element.current, {
      fen,
      orientation,
      viewOnly: true,
      coordinates: true,
    });
    return () => {
      ground.current?.destroy();
      ground.current = null;
    };
  }, []);

  useEffect(() => {
    const lastMoveKeys = lastMove ? (lastMove as [Key, Key]) : undefined;
    ground.current?.set({
      fen,
      orientation,
      lastMove: lastMoveKeys,
      drawable: {
        autoShapes: previewMove
          ? [
              {
                orig: previewMove.slice(0, 2) as Key,
                dest: previewMove.slice(2, 4) as Key,
                brush: "blue",
              },
            ]
          : [],
      },
    });
  }, [fen, lastMove, orientation, previewMove]);

  return <div ref={element} className="board" aria-label="Chess position" />;
}
