import { useState } from "react";
import { withDisplayClocks } from "../displayClocks";
import type { ParsedGame } from "../lichess/pgn";
import { clockTrace, formatLowClock } from "../review/clockTrace";
import { formatPlayedAt, formatTimeControl, pickerOutcome } from "../review/gameMeta";
import type { AccountIdentity, Phase, Site } from "../useReview";
import { AccountForm } from "./AccountForm";
import { ClockSparkline } from "./ClockSparkline";
import { PickerFooter } from "./PickerFooter";
import { ViewLink } from "./ViewLink";

interface GamePickerProps {
  site: Site;
  username: string;
  phase: Phase;
  error: string | null;
  games: ParsedGame[];
  pageGames: ParsedGame[];
  page: number;
  pageCount: number;
  fetchStep: number;
  isFetchingMore: boolean;
  lastFetchedAt: number | null;
  homeHref: string;
  onLoadAccount: (account: AccountIdentity) => Promise<boolean>;
  onReview: (game: ParsedGame) => Promise<void>;
  onSetPage: (page: number) => void;
  onFetchMore: () => Promise<void>;
  onRefresh: () => Promise<boolean>;
  onShowLanding: () => void;
  onClearError: () => void;
}

/** Recent games for the restored account, with account switching subordinate. */
export function GamePicker({
  site,
  username,
  phase,
  error,
  games,
  pageGames,
  page,
  pageCount,
  fetchStep,
  isFetchingMore,
  lastFetchedAt,
  homeHref,
  onLoadAccount,
  onReview,
  onSetPage,
  onFetchMore,
  onRefresh,
  onShowLanding,
  onClearError,
}: GamePickerProps) {
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const now = Date.now();

  async function loadReplacement(account: AccountIdentity): Promise<boolean> {
    const loaded = await onLoadAccount(account);
    if (loaded) setSwitcherOpen(false);
    return loaded;
  }

  return (
    <main className="picker-page">
      <a className="skip-link" href="#game-picker-title">
        Skip to main content
      </a>
      <header className="picker-header">
        <div className="picker-navigation">
          <ViewLink
            href={homeHref}
            className="picker-brand"
            ariaLabel="Swindlefish home"
            translate="no"
            onNavigate={onShowLanding}
          >
            Swindlefish
          </ViewLink>
          <ViewLink
            href={homeHref}
            className="picker-how"
            onNavigate={onShowLanding}
          >
            How it works
          </ViewLink>
        </div>

        <div className="picker-account">
          <span>
            <strong translate="no">{username}</strong> on{" "}
            {site === "lichess" ? "Lichess" : "chess.com"}
          </span>
          <button
            type="button"
            className="account-switch-action"
            aria-expanded={switcherOpen}
            aria-controls="account-switcher"
            onClick={() => {
              onClearError();
              setSwitcherOpen((open) => !open);
            }}
          >
            Change player
          </button>
        </div>
      </header>

      {switcherOpen ? (
        <section
          id="account-switcher"
          className="account-switcher"
          aria-labelledby="account-switcher-title"
        >
          <div className="account-switcher-heading">
            <div>
              <h2 id="account-switcher-title">Look up another player</h2>
              <p>This list stays here until the new account loads.</p>
            </div>
            <button
              type="button"
              className="account-switcher-cancel"
              onClick={() => {
                onClearError();
                setSwitcherOpen(false);
              }}
            >
              Cancel
            </button>
          </div>
          <AccountForm
            idPrefix="switch-account"
            site={site}
            username={username}
            busy={phase === "fetching"}
            onLoadAccount={loadReplacement}
          />
        </section>
      ) : null}

      <p
        className="account-error picker-error"
        role="status"
        aria-live="polite"
        hidden={!error}
      >
        {error ?? ""}
      </p>

      <div className="picker-intro">
        <h1 id="game-picker-title">Pick a game</h1>
        <p>{games.length === 1 ? "1 recent game is ready." : `${games.length} recent games are ready.`}</p>
      </div>

      <ul className="game-picker">
        {pageGames.map((game) => {
          const playerIsWhite =
            game.white.toLowerCase() === username.trim().toLowerCase();
          const outcome = pickerOutcome({
            ending: game.ending,
            result: game.result,
            playerIsWhite,
          });

          const opponent = playerIsWhite ? game.black : game.white;
          const opponentRating = playerIsWhite ? game.blackRating : game.whiteRating;
          const trace = clockTrace(withDisplayClocks(game), playerIsWhite);
          const played = formatPlayedAt(game.playedAt, now);

          return (
            <li key={game.id} className={`game-picker-row is-${outcome.kind}`}>
              <button type="button" onClick={() => void onReview(game)}>
                <span className="game-players">
                  <span
                    className={`game-side is-${playerIsWhite ? "white" : "black"}`}
                    aria-hidden="true"
                  />
                  <span className="visually-hidden">
                    {playerIsWhite ? "As White," : "As Black,"}
                  </span>
                  <span className="game-opponent" translate="no">
                    vs {opponent}
                  </span>
                  {opponentRating !== null ? (
                    <span className="game-opponent-rating num">{opponentRating}</span>
                  ) : null}
                </span>
                <span className={`game-outcome is-${outcome.kind}`}>
                  <span>{outcome.label}</span>
                  {outcome.method ? (
                    <span className="game-method"> · {outcome.method}</span>
                  ) : null}
                </span>
                <span className="game-time num">
                  {formatTimeControl(game.timeControl)}
                </span>
                <span className="game-clock-trace">
                  {trace ? (
                    <>
                      <ClockSparkline trace={trace} />
                      <span
                        className="game-clock-low num"
                        aria-label={`Lowest recorded clock time: ${formatLowClock(trace.low)}`}
                      >
                        low {formatLowClock(trace.low)}
                      </span>
                    </>
                  ) : null}
                </span>
                <span className="game-played">{played ?? ""}</span>
              </button>
            </li>
          );
        })}
      </ul>

      <PickerFooter
        page={page}
        pageCount={pageCount}
        fetchStep={fetchStep}
        isFetchingMore={isFetchingMore}
        lastFetchedAt={lastFetchedAt}
        onPrevious={() => onSetPage(page - 1)}
        onNext={() => onSetPage(page + 1)}
        onFetchMore={() => void onFetchMore()}
        onRefresh={() => void onRefresh()}
      />
    </main>
  );
}
