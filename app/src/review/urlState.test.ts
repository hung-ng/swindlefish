import { describe, expect, it } from "vitest";
import { parseReviewUrl, reviewSearch } from "./urlState";

describe("parseReviewUrl", () => {
  it("reads a complete shareable review location", () => {
    expect(
      parseReviewUrl("?site=chesscom&user=Alice&page=3&game=g-42"),
    ).toEqual({
      site: "chesscom",
      username: "Alice",
      page: 3,
      gameId: "g-42",
    });
  });

  it("normalises invalid and empty values", () => {
    expect(parseReviewUrl("?site=other&user=%20&page=-4&game=%20")).toEqual({
      site: null,
      username: null,
      page: 1,
      gameId: null,
    });
  });

  it("does not accept fractional or non-numeric pages", () => {
    expect(parseReviewUrl("?page=2.5").page).toBe(1);
    expect(parseReviewUrl("?page=second").page).toBe(1);
  });
});

describe("reviewSearch", () => {
  it("writes account, page, and selected game", () => {
    expect(
      reviewSearch("", {
        site: "lichess",
        username: " thibault ",
        page: 2,
        gameId: "abc123",
      }),
    ).toBe("?site=lichess&user=thibault&page=2&game=abc123");
  });

  it("omits default page and absent game", () => {
    expect(
      reviewSearch("", {
        site: "lichess",
        username: "thibault",
        page: 1,
      }),
    ).toBe("?site=lichess&user=thibault");
  });

  it("preserves query parameters owned by a host page", () => {
    expect(
      reviewSearch("?embed=compact", {
        site: "chesscom",
        username: "alice",
        page: 1,
      }),
    ).toBe("?embed=compact&site=chesscom&user=alice");
  });

  it("removes all app parameters for an empty account", () => {
    expect(
      reviewSearch("?embed=compact&site=lichess&user=alice&page=2&game=g1", {
        site: "lichess",
        username: "",
        page: 1,
      }),
    ).toBe("?embed=compact");
  });
});
