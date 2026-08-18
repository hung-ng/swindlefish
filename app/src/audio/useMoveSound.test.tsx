import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { MoveSoundKind } from "./moveSound";
import { useMoveSound } from "./useMoveSound";

function Harness({
  ply,
  play,
  kind = "move",
  muted = false,
}: {
  ply: string | number | null;
  play: (kind: MoveSoundKind) => void;
  kind?: MoveSoundKind;
  muted?: boolean;
}) {
  useMoveSound(ply, play, kind, muted);
  return null;
}

describe("useMoveSound", () => {
  it("plays once for each newly displayed move, not the start or the same ply", () => {
    const play = vi.fn();
    const { rerender } = render(<Harness ply={null} play={play} />);
    expect(play).not.toHaveBeenCalled();

    rerender(<Harness ply={1} play={play} />);
    expect(play).toHaveBeenCalledTimes(1);

    rerender(<Harness ply={1} play={play} />);
    expect(play).toHaveBeenCalledTimes(1);

    rerender(<Harness ply={2} play={play} />);
    expect(play).toHaveBeenCalledTimes(2);

    rerender(<Harness ply={null} play={play} />);
    expect(play).toHaveBeenCalledTimes(2);
  });

  it("plays nothing while muted, and resumes on the next new ply", () => {
    const play = vi.fn();
    const { rerender } = render(<Harness ply={null} play={play} muted />);

    rerender(<Harness ply={1} play={play} muted />);
    expect(play).not.toHaveBeenCalled();

    rerender(<Harness ply={2} play={play} />);
    expect(play).toHaveBeenCalledTimes(1);
  });

  it("passes the kind of the move that produced the position", () => {
    const play = vi.fn();
    const { rerender } = render(<Harness ply={null} play={play} />);

    rerender(<Harness ply={1} play={play} kind="capture" />);
    expect(play).toHaveBeenCalledWith("capture");
  });

  it("does not replay when only the kind changes", () => {
    // The sound belongs to the arrival of a new ply, not to a re-render; a
    // grade landing mid-analysis must not re-trigger it.
    const play = vi.fn();
    const { rerender } = render(<Harness ply={1} play={play} kind="move" />);
    expect(play).toHaveBeenCalledTimes(1);

    rerender(<Harness ply={1} play={play} kind="check" />);
    expect(play).toHaveBeenCalledTimes(1);
  });

  it("plays for distinct scratch-move identities", () => {
    const play = vi.fn();
    const { rerender } = render(<Harness ply={1} play={play} />);

    rerender(<Harness ply="scratch:move-a" play={play} />);
    rerender(<Harness ply="scratch:move-b" play={play} kind="capture" />);

    expect(play).toHaveBeenCalledTimes(3);
    expect(play).toHaveBeenLastCalledWith("capture");
  });
});
