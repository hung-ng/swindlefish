import { Chessground } from "chessground";
import { Chess } from "chess.js";
import type { Api as ChessgroundApi } from "chessground/api";
import type { DrawShape } from "chessground/draw";
import type { Key } from "chessground/types";
import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import "chessground/assets/chessground.base.css";
import "chessground/assets/chessground.brown.css";
import "chessground/assets/chessground.cburnett.css";

interface BoardProps {
  fen: string;
  orientation?: "white" | "black";
  lastMove?: [string, string];
  previewMove?: string;
  annotation?: BoardAnnotation;
  onMoveRequest?: (move: { from: string; to: string }) => void;
  trustEventsForTesting?: boolean;
}

export interface BoardAnnotation {
  square: string;
  symbol: "!!" | "!" | "★" | "?!" | "?" | "??";
  tone: "positive" | "negative";
}

function shapesFor(
  previewMove: string | undefined,
  annotation: BoardAnnotation | undefined,
  keyboardCursor?: Key,
): DrawShape[] {
  return [
    ...(previewMove
      ? [{
          orig: previewMove.slice(0, 2) as Key,
          dest: previewMove.slice(2, 4) as Key,
          brush: "blue",
        }]
      : []),
    ...(annotation
      ? [{
          orig: annotation.square as Key,
          label: {
            text: annotation.symbol,
            fill: annotation.tone === "positive" ? "#8fa9ff" : "#f1a49e",
          },
        }]
      : []),
    ...(keyboardCursor
      ? [{
          orig: keyboardCursor,
          brush: "yellow",
          modifiers: { lineWidth: 5 },
        }]
      : []),
  ];
}

const FILES = ["a", "b", "c", "d", "e", "f", "g", "h"] as const;

function moveKeyboardCursor(
  square: Key,
  key: "ArrowUp" | "ArrowDown" | "ArrowLeft" | "ArrowRight",
  orientation: "white" | "black",
): Key {
  const file = FILES.indexOf(square[0] as (typeof FILES)[number]);
  const rank = Number(square[1]) - 1;
  const direction = orientation === "white" ? 1 : -1;
  const fileDelta = key === "ArrowRight" ? direction : key === "ArrowLeft" ? -direction : 0;
  const rankDelta = key === "ArrowUp" ? direction : key === "ArrowDown" ? -direction : 0;
  const nextFile = Math.max(0, Math.min(7, file + fileDelta));
  const nextRank = Math.max(0, Math.min(7, rank + rankDelta));
  return `${FILES[nextFile]}${nextRank + 1}` as Key;
}

export function legalDests(fen: string): Map<Key, Key[]> {
  const chess = new Chess(fen);
  const dests = new Map<Key, Key[]>();
  for (const move of chess.moves({ verbose: true })) {
    const from = move.from as Key;
    const to = move.to as Key;
    const existing = dests.get(from) ?? [];
    if (!existing.includes(to)) existing.push(to);
    dests.set(from, existing);
  }
  return dests;
}

export function Board({
  fen,
  orientation = "white",
  lastMove,
  previewMove,
  annotation,
  onMoveRequest,
  trustEventsForTesting = false,
}: BoardProps) {
  const element = useRef<HTMLDivElement>(null);
  const ground = useRef<ChessgroundApi | null>(null);
  const instructionsId = useId();
  const statusId = useId();
  const [keyboardActive, setKeyboardActive] = useState(false);
  const [keyboardCursor, setKeyboardCursor] = useState<Key>("a1");
  const [keyboardOrigin, setKeyboardOrigin] = useState<Key | null>(null);
  const [keyboardStatus, setKeyboardStatus] = useState("");
  const dests = useMemo(() => legalDests(fen), [fen]);
  const interactive = onMoveRequest !== undefined;

  useEffect(() => {
    if (!element.current) return undefined;
    ground.current = Chessground(element.current, {
      fen,
      orientation,
      viewOnly: !interactive,
      coordinates: true,
      trustAllEvents: trustEventsForTesting,
      turnColor: new Chess(fen).turn() === "w" ? "white" : "black",
      ...(onMoveRequest
        ? {
            movable: {
              color: new Chess(fen).turn() === "w" ? "white" : "black",
              free: false,
              dests,
              events: {
                after: (from, to) => onMoveRequest({ from, to }),
              },
            },
          }
        : {}),
      drawable: { autoShapes: shapesFor(previewMove, annotation) },
    });
    return () => {
      ground.current?.destroy();
      ground.current = null;
    };
  }, [interactive]);

  useEffect(() => {
    const lastMoveKeys = lastMove ? (lastMove as [Key, Key]) : undefined;
    ground.current?.set({
      fen,
      orientation,
      viewOnly: !interactive,
      lastMove: lastMoveKeys,
      turnColor: new Chess(fen).turn() === "w" ? "white" : "black",
      movable: onMoveRequest
        ? {
            color: new Chess(fen).turn() === "w" ? "white" : "black",
            free: false,
            dests,
            events: {
              after: (from, to) => onMoveRequest({ from, to }),
            },
          }
        : { color: undefined, dests: undefined },
    });
  }, [dests, fen, interactive, lastMove, onMoveRequest, orientation]);

  useEffect(() => {
    ground.current?.set({
      drawable: {
        autoShapes: shapesFor(
          previewMove,
          annotation,
          keyboardActive ? keyboardCursor : undefined,
        ),
      },
    });
  }, [annotation, keyboardActive, keyboardCursor, previewMove]);

  useEffect(() => {
    setKeyboardOrigin(null);
  }, [fen]);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!onMoveRequest) return;
    if (
      event.key === "ArrowUp" ||
      event.key === "ArrowDown" ||
      event.key === "ArrowLeft" ||
      event.key === "ArrowRight"
    ) {
      event.preventDefault();
      event.stopPropagation();
      const next = moveKeyboardCursor(keyboardCursor, event.key, orientation);
      setKeyboardCursor(next);
      setKeyboardStatus(`Keyboard cursor ${next}.`);
      return;
    }

    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      ground.current?.selectSquare(null);
      setKeyboardOrigin(null);
      setKeyboardStatus(`Selection cancelled. Keyboard cursor ${keyboardCursor}.`);
      return;
    }

    if (event.key !== "Enter" && event.key !== " " && event.key !== "Spacebar") return;
    event.preventDefault();
    event.stopPropagation();

    const legalFromCursor = dests.get(keyboardCursor) ?? [];
    if (keyboardOrigin === null) {
      if (legalFromCursor.length === 0) {
        setKeyboardStatus(`${keyboardCursor} has no movable piece.`);
        return;
      }
      ground.current?.selectSquare(keyboardCursor, true);
      setKeyboardOrigin(keyboardCursor);
      setKeyboardStatus(`${keyboardCursor} selected. Choose a destination square.`);
      return;
    }

    const legalDestinations = dests.get(keyboardOrigin) ?? [];
    if (legalDestinations.includes(keyboardCursor)) {
      const from = keyboardOrigin;
      ground.current?.selectSquare(null);
      setKeyboardOrigin(null);
      setKeyboardStatus(`${from} to ${keyboardCursor}.`);
      onMoveRequest({ from, to: keyboardCursor });
      return;
    }

    if (legalFromCursor.length > 0) {
      ground.current?.selectSquare(keyboardCursor, true);
      setKeyboardOrigin(keyboardCursor);
      setKeyboardStatus(`${keyboardCursor} selected. Choose a destination square.`);
      return;
    }

    setKeyboardStatus(`${keyboardCursor} is not a legal destination from ${keyboardOrigin}.`);
  };

  return (
    <>
      <div
        ref={element}
        className="board"
        role="group"
        aria-label={
          onMoveRequest
            ? `Chess position. Keyboard cursor ${keyboardCursor}${
                keyboardOrigin ? `, ${keyboardOrigin} selected` : ""
              }.`
            : "Chess position"
        }
        aria-describedby={onMoveRequest ? instructionsId : undefined}
        aria-keyshortcuts={onMoveRequest ? "ArrowUp ArrowDown ArrowLeft ArrowRight Enter Space Escape" : undefined}
        tabIndex={onMoveRequest ? 0 : undefined}
        onFocus={() => setKeyboardActive(true)}
        onBlur={() => {
          setKeyboardActive(false);
          ground.current?.selectSquare(null);
          setKeyboardOrigin(null);
        }}
        onKeyDown={onKeyDown}
      />
      {onMoveRequest ? (
        <>
          <p id={instructionsId} className="visually-hidden">
            Use the arrow keys to move the keyboard cursor. Press Enter or Space to
            select a piece and its destination. Press Escape to cancel selection.
          </p>
          <p id={statusId} className="visually-hidden" role="status" aria-live="polite">
            {keyboardStatus}
          </p>
        </>
      ) : null}
    </>
  );
}
