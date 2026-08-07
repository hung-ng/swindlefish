import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useMoveSound } from "./useMoveSound";

function Harness({ ply, play }: { ply: number | null; play: () => void }) {
  useMoveSound(ply, play);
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
});
