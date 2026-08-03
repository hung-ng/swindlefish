import { useState } from "react";
import { GameView } from "./GameView";
import { ImportView } from "./import/ImportView";
import { RunsView } from "./runs/RunsView";

type View = "import" | "runs";

export function App() {
  const [gameId, setGameId] = useState<string | null>(null);
  const [view, setView] = useState<View>("import");

  function navigate(next: View) {
    setView(next);
    setGameId(null);
  }

  return (
    <div className="app-shell">
      <header className="app-header">
        <button className="wordmark" type="button" onClick={() => navigate("import")}>
          <strong>swindlefish</strong>
          <span>research instrument</span>
        </button>
        <nav aria-label="Primary navigation">
          <button
            className={`nav-button ${view === "import" ? "is-active" : ""}`}
            type="button"
            onClick={() => navigate("import")}
          >
            Import
          </button>
          <button
            className={`nav-button ${view === "runs" ? "is-active" : ""}`}
            type="button"
            onClick={() => navigate("runs")}
          >
            Runs
          </button>
        </nav>
      </header>
      <main>
        {gameId !== null ? (
          <GameView gameId={gameId} onBack={() => setGameId(null)} />
        ) : view === "import" ? (
          <ImportView onOpenGame={setGameId} />
        ) : (
          <RunsView />
        )}
      </main>
    </div>
  );
}
