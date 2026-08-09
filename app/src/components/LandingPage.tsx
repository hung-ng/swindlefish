import type { AccountIdentity, Site } from "../useReview";
import { AccountForm } from "./AccountForm";
import { ViewLink } from "./ViewLink";

export const LANDING_POSITION_FEN =
  "r1bq1rk1/ppp1np2/3pp1pp/5N2/2B1P2Q/3P2P1/PPP2P1P/5RK1 w - - 0 1";

const LANDING_PIECES = [
  { square: "a8", glyph: "♜", side: "black", file: 0, row: 0 },
  { square: "c8", glyph: "♝", side: "black", file: 2, row: 0 },
  { square: "d8", glyph: "♛", side: "black", file: 3, row: 0 },
  { square: "f8", glyph: "♜", side: "black", file: 5, row: 0 },
  { square: "g8", glyph: "♚", side: "black", file: 6, row: 0 },
  { square: "a7", glyph: "♟", side: "black", file: 0, row: 1 },
  { square: "b7", glyph: "♟", side: "black", file: 1, row: 1 },
  { square: "c7", glyph: "♟", side: "black", file: 2, row: 1 },
  { square: "e7", glyph: "♞", side: "black", file: 4, row: 1 },
  { square: "f7", glyph: "♟", side: "black", file: 5, row: 1 },
  { square: "d6", glyph: "♟", side: "black", file: 3, row: 2 },
  { square: "e6", glyph: "♟", side: "black", file: 4, row: 2 },
  { square: "g6", glyph: "♟", side: "black", file: 6, row: 2 },
  { square: "h6", glyph: "♟", side: "black", file: 7, row: 2 },
  { square: "f5", glyph: "♘", side: "white", file: 5, row: 3 },
  { square: "c4", glyph: "♗", side: "white", file: 2, row: 4 },
  { square: "e4", glyph: "♙", side: "white", file: 4, row: 4 },
  { square: "h4", glyph: "♕", side: "white", file: 7, row: 4 },
  { square: "d3", glyph: "♙", side: "white", file: 3, row: 5 },
  { square: "g3", glyph: "♙", side: "white", file: 6, row: 5 },
  { square: "a2", glyph: "♙", side: "white", file: 0, row: 6 },
  { square: "b2", glyph: "♙", side: "white", file: 1, row: 6 },
  { square: "c2", glyph: "♙", side: "white", file: 2, row: 6 },
  { square: "f2", glyph: "♙", side: "white", file: 5, row: 6 },
  { square: "h2", glyph: "♙", side: "white", file: 7, row: 6 },
  { square: "f1", glyph: "♖", side: "white", file: 5, row: 7 },
  { square: "g1", glyph: "♔", side: "white", file: 6, row: 7 },
] as const;

interface LandingPageProps {
  site: Site;
  username: string;
  busy: boolean;
  error: string | null;
  hasGames: boolean;
  gamesHref: string;
  onLoadAccount: (account: AccountIdentity) => Promise<boolean>;
  onBackToGames: () => void;
}

/** First-visit explanation for a review calibrated to the people and clocks. */
export function LandingPage({
  site,
  username,
  busy,
  error,
  hasGames,
  gamesHref,
  onLoadAccount,
  onBackToGames,
}: LandingPageProps) {
  return (
    <main className="landing-page">
      <a className="skip-link" href="#landing-title">
        Skip to main content
      </a>
      <header className="landing-header">
        <span className="landing-brand" translate="no">
          Swindlefish
        </span>
        <span className="landing-product">Practical game review</span>
        {hasGames ? (
          <ViewLink
            href={gamesHref}
            className="landing-back"
            onNavigate={onBackToGames}
          >
            Back to my games
          </ViewLink>
        ) : null}
      </header>

      <section className="landing-hero" aria-labelledby="landing-title">
        <div className="landing-copy">
          <h1 id="landing-title">You were losing. They had 18 seconds.</h1>
          <p>
            Swindlefish reviews the position you actually had, with your rating,
            your opponent, and both clocks in view.
          </p>
          <AccountForm
            idPrefix="landing-account"
            site={site}
            username={username}
            busy={busy}
            onLoadAccount={onLoadAccount}
          />
          <p className="landing-privacy">No account or sign in needed.</p>
          <p
            className="account-error"
            role="status"
            aria-live="polite"
            hidden={!error}
          >
            {error ?? ""}
          </p>
        </div>

        <figure className="landing-position">
          <div className="landing-board" aria-hidden="true">
            {LANDING_PIECES.map((piece) => (
              <span
                key={piece.square}
                className={`landing-piece is-${piece.side}`}
                data-square={piece.square}
                style={{
                  left: `${piece.file * 12.5}%`,
                  top: `${piece.row * 12.5}%`,
                }}
              >
                {piece.glyph}
              </span>
            ))}
          </div>
          <span
            className="landing-clock num"
            aria-label="Opponent has 18 seconds remaining"
          >
            0:18
          </span>
          <figcaption>
            <strong>The position looked bad.</strong>
            Your opponent still had to win it with 18 seconds left.
          </figcaption>
        </figure>
      </section>

      <section
        className="landing-explanation"
        aria-labelledby="landing-explanation-title"
      >
        <h2 id="landing-explanation-title">A better read on the same position.</h2>
        <p>
          The engine tells us what is on the board. Swindlefish then reads that
          position through the ratings and clocks that were actually there. The
          review describes chances a real player could use, not perfect play.
        </p>
      </section>
    </main>
  );
}
