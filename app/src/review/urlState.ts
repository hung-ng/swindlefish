import type { Site } from "../useReview";

export interface ReviewUrlState {
  site: Site | null;
  username: string | null;
  /** One-based, because this value is visible and shareable. */
  page: number;
  gameId: string | null;
}

/** Read only the URL state this app owns; unrelated query params survive writes. */
export function parseReviewUrl(search: string): ReviewUrlState {
  const params = new URLSearchParams(search);
  const rawSite = params.get("site");
  const rawUsername = params.get("user")?.trim() ?? "";
  const rawPage = Number(params.get("page"));
  const rawGame = params.get("game")?.trim() ?? "";

  return {
    site: rawSite === "lichess" || rawSite === "chesscom" ? rawSite : null,
    username: rawUsername.length > 0 ? rawUsername : null,
    page:
      Number.isSafeInteger(rawPage) && rawPage > 0
        ? rawPage
        : 1,
    gameId: rawGame.length > 0 ? rawGame : null,
  };
}

/** Merge app state into a search string without discarding unrelated params. */
export function reviewSearch(
  currentSearch: string,
  state: {
    site: Site;
    username: string;
    page: number;
    gameId?: string | null;
  },
): string {
  const params = new URLSearchParams(currentSearch);
  const username = state.username.trim();

  if (username.length === 0) {
    params.delete("site");
    params.delete("user");
    params.delete("page");
    params.delete("game");
  } else {
    params.set("site", state.site);
    params.set("user", username);
    if (state.page > 1) params.set("page", String(state.page));
    else params.delete("page");
    if (state.gameId) params.set("game", state.gameId);
    else params.delete("game");
  }

  const encoded = params.toString();
  return encoded.length > 0 ? `?${encoded}` : "";
}
