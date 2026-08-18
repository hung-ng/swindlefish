import { useEffect, useLayoutEffect, useState } from "react";
import { GamePicker } from "./components/GamePicker";
import { LandingPage } from "./components/LandingPage";
import { ReviewWorkspace } from "./components/ReviewWorkspace";
import {
  RenderedFixtureApp,
  renderedFixtureFrom,
} from "./RenderedFixtureApp";
import { FETCH_MORE_STEP, useReview } from "./useReview";

export { playerSide } from "./playerSide";

type AppView = "landing" | "games";

function requestedView(search: string): AppView | null {
  const value = new URLSearchParams(search).get("view");
  return value === "home" ? "landing" : null;
}

function hasSharedAccount(search: string): boolean {
  return (new URLSearchParams(search).get("user")?.trim().length ?? 0) > 0;
}

function viewHref(next: AppView): string {
  if (typeof window === "undefined") return next === "landing" ? "?view=home" : ".";

  const params = new URLSearchParams(window.location.search);
  if (next === "landing") {
    params.set("view", "home");
    params.delete("game");
  } else {
    params.delete("view");
  }
  const encoded = params.toString();
  return `${window.location.pathname}${encoded ? `?${encoded}` : ""}${window.location.hash}`;
}

export function App() {
  const fixture = import.meta.env.DEV && typeof window !== "undefined"
    ? renderedFixtureFrom(window.location.search)
    : null;
  return fixture ? <RenderedFixtureApp fixture={fixture} /> : <ReviewProduct />;
}

function ReviewProduct() {
  const {
    username,
    site,
    phase,
    error,
    games,
    reviewed,
    current,
    progress,
    report,
    isComplete,
    orientation,
    analysisServices,
    loadGames,
    loadAccount,
    clearError,
    review,
    page,
    setPage,
    pageCount,
    pageGames,
    fetchMore,
    isFetchingMore,
    lastFetchedAt,
    backToPicker,
  } = useReview();

  const [view, setView] = useState<AppView>(() => {
    if (typeof window !== "undefined" && requestedView(window.location.search)) {
      return "landing";
    }
    if (
      games.length > 0 ||
      (typeof window !== "undefined" && hasSharedAccount(window.location.search))
    ) {
      return "games";
    }
    return "landing";
  });

  function showView(next: AppView, mode: "push" | "replace") {
    setView(next);
    if (typeof window === "undefined") return;

    const state = { ...window.history.state, swindlefishView: next };
    if (mode === "push") window.history.pushState(state, "", viewHref(next));
    else window.history.replaceState(state, "", viewHref(next));
  }

  function showLanding() {
    if (current !== null) backToPicker();
    showView("landing", "push");
  }

  async function loadAndShowGames(account: {
    site: "lichess" | "chesscom";
    username: string;
  }): Promise<boolean> {
    const loaded = await loadAccount(account);
    if (loaded) showView("games", "replace");
    return loaded;
  }

  useEffect(() => {
    const onPopState = () => {
      const fromUrl = requestedView(window.location.search);
      setView(fromUrl ?? (games.length > 0 ? "games" : "landing"));
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [games.length]);

  useLayoutEffect(() => {
    // These are distinct screens even though the app stays on one document.
    // Do not carry a scrolled landing/list position into the next screen.
    document.documentElement.scrollTop = 0;
    document.body.scrollTop = 0;
  }, [view, current?.id]);

  if (current && (phase === "reviewing" || phase === "done")) {
    return (
      <ReviewWorkspace
        game={current}
        reviewed={reviewed}
        report={report}
        orientation={orientation}
        isComplete={isComplete}
        progress={progress}
        site={site}
        analysisServices={analysisServices}
        onBack={backToPicker}
        onHome={showLanding}
        homeHref={viewHref("landing")}
      />
    );
  }

  if (view === "landing" || games.length === 0) {
    return (
      <LandingPage
        site={site}
        username={username}
        busy={phase === "fetching"}
        error={error}
        hasGames={games.length > 0}
        gamesHref={viewHref("games")}
        onLoadAccount={loadAndShowGames}
        onBackToGames={() => showView("games", "push")}
      />
    );
  }

  return (
    <GamePicker
      site={site}
      username={username}
      phase={phase}
      error={error}
      games={games}
      pageGames={pageGames}
      page={page}
      pageCount={pageCount}
      fetchStep={FETCH_MORE_STEP}
      isFetchingMore={isFetchingMore}
      lastFetchedAt={lastFetchedAt}
      homeHref={viewHref("landing")}
      onLoadAccount={loadAndShowGames}
      onReview={review}
      onSetPage={setPage}
      onFetchMore={fetchMore}
      onRefresh={loadGames}
      onShowLanding={showLanding}
      onClearError={clearError}
    />
  );
}
