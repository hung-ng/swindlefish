import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

describe("the DOM test environment", () => {
  it("renders React into jsdom", () => {
    render(<p>practical review</p>);
    expect(screen.getByText("practical review")).toBeInTheDocument();
  });
});
