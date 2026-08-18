import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { PromotionChooser } from "./PromotionChooser";

describe("PromotionChooser", () => {
  it("focuses the first real-piece choice and restores the opener", async () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    opener.focus();
    const { container, unmount } = render(
      <PromotionChooser
        request={{ from: "a7", to: "a8" }}
        color="white"
        onChoose={() => {}}
        onCancel={() => {}}
      />,
    );
    expect(screen.getByRole("button", { name: "Promote to queen" })).toHaveFocus();
    expect(container.querySelector("piece.queen.white")).toBeInTheDocument();
    expect(container.querySelectorAll("piece")).toHaveLength(4);
    unmount();
    expect(opener).toHaveFocus();
    opener.remove();
  });

  it("closes with Escape", async () => {
    const onCancel = vi.fn();
    render(
      <PromotionChooser
        request={{ from: "a7", to: "a8" }}
        color="white"
        onChoose={() => {}}
        onCancel={onCancel}
      />,
    );
    await userEvent.keyboard("{Escape}");
    expect(onCancel).toHaveBeenCalled();
  });
});
