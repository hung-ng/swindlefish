import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Site } from "../useReview";
import { SitePicker } from "./SitePicker";

function PickerHarness() {
  const [site, setSite] = useState<Site>("lichess");
  return (
    <SitePicker
      id="site"
      name="site"
      value={site}
      onChange={setSite}
    />
  );
}

describe("SitePicker", () => {
  it("renders a themed listbox and selects a site", async () => {
    const user = userEvent.setup();
    render(<PickerHarness />);

    const trigger = screen.getByRole("button", { name: "Site" });
    expect(trigger).toHaveTextContent("Lichess");

    await user.click(trigger);
    expect(screen.getByRole("listbox", { name: "Site" })).toBeVisible();
    expect(screen.getByRole("option", { name: "Lichess" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    await user.click(screen.getByRole("option", { name: "chess.com" }));
    expect(trigger).toHaveTextContent("chess.com");
    expect(trigger).toHaveFocus();
    expect(screen.queryByRole("listbox", { name: "Site" })).toBeNull();
  });

  it("supports arrow keys, selection, and Escape", async () => {
    const user = userEvent.setup();
    render(<PickerHarness />);

    const trigger = screen.getByRole("button", { name: "Site" });
    trigger.focus();
    await user.keyboard("{ArrowDown}");

    expect(screen.getByRole("option", { name: "Lichess" })).toHaveFocus();
    await user.keyboard("{ArrowDown}{Enter}");
    expect(trigger).toHaveTextContent("chess.com");
    expect(trigger).toHaveFocus();

    await user.keyboard("{ArrowDown}{Escape}");
    expect(screen.queryByRole("listbox", { name: "Site" })).toBeNull();
    expect(trigger).toHaveFocus();
  });
});
