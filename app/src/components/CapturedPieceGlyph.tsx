import type { ReactNode } from "react";
import type { PieceKind } from "../review/material";

/**
 * A compact material-ledger set, deliberately separate from the board artwork.
 * Captures are interface glyphs rather than miniature playable pieces, so the
 * shapes favor a common baseline, legibility at 20px, and tight overlap.
 */
const GLYPHS: Record<PieceKind, ReactNode> = {
  p: (
    <>
      <circle className="captured-glyph-body" cx="16" cy="8" r="4" />
      <path
        className="captured-glyph-body"
        d="M12 13c.2 3.1 1.4 5.3 3 6.8-4.2 1.4-6.7 4.1-7.4 7.7h16.8c-.7-3.6-3.2-6.3-7.4-7.7 1.6-1.5 2.8-3.7 3-6.8z"
      />
      <path className="captured-glyph-detail" d="M10.2 24.2h11.6" />
    </>
  ),
  r: (
    <>
      <path
        className="captured-glyph-body"
        d="M7.5 5.5H12v3h2v-3h4v3h2v-3h4.5v7l-2.8 2.7v8.1l2.8 4.2h-17l2.8-4.2v-8.1l-2.8-2.7z"
      />
      <path className="captured-glyph-detail" d="M10.3 15.2h11.4M9.2 23.3h13.6" />
    </>
  ),
  b: (
    <>
      <path
        className="captured-glyph-body"
        d="M16 4.5c4.2 3.2 6.2 6.1 6.2 9.2 0 2.8-1.5 5.1-4 6.6 4 1.3 6.3 3.7 6.9 7.2H6.9c.6-3.5 2.9-5.9 6.9-7.2-2.5-1.5-4-3.8-4-6.6 0-3.1 2-6 6.2-9.2z"
      />
      <path className="captured-glyph-detail" d="m18.6 8.1-5.2 7.3M9.8 23.4h12.4" />
    </>
  ),
  n: (
    <>
      <path
        className="captured-glyph-body"
        d="M7.2 27.5h18c-.7-3.8-2.4-6.8-5.1-8.9 2.5-4.4 1.7-9.5-2-13.1l-1.4 4.3-5-3.1.4 5.2c-2.8 2.3-4.5 5.1-5.2 8.4 3.1-.1 5.8-1.5 8-4-1 4.9-3.5 8.1-7.7 11.2z"
      />
      <circle className="captured-glyph-eye" cx="16.8" cy="11.4" r="1" />
      <path className="captured-glyph-detail" d="M10.2 24.6h12.4" />
    </>
  ),
  q: (
    <>
      <path
        className="captured-glyph-body"
        d="m6.2 9.2 5 6.2L13 6.8l3 7.6 3-7.6 1.8 8.6 5-6.2-3.1 13H9.3z"
      />
      <path className="captured-glyph-body" d="M8.8 23.6h14.4l2 3.9H6.8z" />
      <path className="captured-glyph-detail" d="M9.3 22.2h13.4" />
      <circle className="captured-glyph-crown" cx="6.2" cy="8.5" r="1.4" />
      <circle className="captured-glyph-crown" cx="13" cy="6.1" r="1.4" />
      <circle className="captured-glyph-crown" cx="19" cy="6.1" r="1.4" />
      <circle className="captured-glyph-crown" cx="25.8" cy="8.5" r="1.4" />
    </>
  ),
};

export function CapturedPieceGlyph({
  kind,
  color,
}: {
  kind: PieceKind;
  color: "white" | "black";
}) {
  return (
    <svg
      className={`captured-icon captured-glyph is-${color}`}
      viewBox="0 0 32 32"
      aria-hidden="true"
      focusable="false"
    >
      {GLYPHS[kind]}
    </svg>
  );
}
