import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { PickerFooter } from "./PickerFooter";

const BASE = {
  page: 1,
  pageCount: 3,
  fetchStep: 30,
  isFetchingMore: false,
  lastFetchedAt: Date.parse("2026-08-08T17:15:00Z"),
  onPrevious: vi.fn(),
  onNext: vi.fn(),
  onFetchMore: vi.fn(),
  onRefresh: vi.fn(),
};

describe("PickerFooter", () => {
  it("keeps previous, count, and next as one pagination group", async () => {
    const onPrevious = vi.fn();
    const onNext = vi.fn();
    render(
      <PickerFooter {...BASE} onPrevious={onPrevious} onNext={onNext} />,
    );

    expect(screen.getByLabelText("Page 2 of 3")).toHaveTextContent("Page 2 / 3");
    await userEvent.click(screen.getByRole("button", { name: /previous/i }));
    await userEvent.click(screen.getByRole("button", { name: /^next/i }));
    expect(onPrevious).toHaveBeenCalledOnce();
    expect(onNext).toHaveBeenCalledOnce();
  });

  it("disables Previous on the first page", () => {
    render(<PickerFooter {...BASE} page={0} />);
    expect(screen.getByRole("button", { name: /previous/i })).toBeDisabled();
  });

  it("turns the forward control into Load more on the last page", async () => {
    const onFetchMore = vi.fn();
    render(
      <PickerFooter
        {...BASE}
        page={2}
        onFetchMore={onFetchMore}
      />,
    );

    expect(screen.queryByRole("button", { name: /^next/i })).toBeNull();
    await userEvent.click(
      screen.getByRole("button", { name: /load 30 more/i }),
    );
    expect(onFetchMore).toHaveBeenCalledOnce();
  });

  it("states and disables the loading action", () => {
    render(<PickerFooter {...BASE} page={2} isFetchingMore />);
    expect(screen.getByRole("button", { name: "Loading…" })).toBeDisabled();
  });

  it("separates freshness from Refresh", async () => {
    const onRefresh = vi.fn();
    render(<PickerFooter {...BASE} onRefresh={onRefresh} />);

    expect(screen.getByText(/Updated/)).toBeInTheDocument();
    expect(screen.getByText(/Updated/).querySelector("time")).not.toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /refresh/i }));
    expect(onRefresh).toHaveBeenCalledOnce();
  });

  it("omits freshness honestly when the source time is unknown", () => {
    render(<PickerFooter {...BASE} lastFetchedAt={null} />);
    expect(screen.queryByText(/Updated/)).toBeNull();
    expect(screen.queryByRole("button", { name: /refresh/i })).toBeNull();
  });
});
