# Swindlefish

Swindlefish reviews finished chess games. Stockfish evaluates the board.
The practical score estimates how much of the point a player will earn
given both players' ratings and clocks. A winning position can be hard
to convert with five seconds left and only one move that keeps the lead.

## Quick start

```bash
cd app
npm ci
npm run dev
```

Open the address Vite prints, enter a Lichess or Chess.com username and
pick a finished game. Replay the moves or open **Moments** to find
turning points. **Why?** explains the score for the selected move.

Stockfish runs in a browser worker. The public app needs no Python
environment, private networks or application server. Use it only after
the game ends. Running an engine during a live game is cheating.

## Which model to use

The public app defaults to v2 with classical Stockfish 16 at depth 12.
To try the model selected in the [November study](docs/grading.md), run
`VITE_SWINDLEFISH_CURVE=v6.1 npm run dev` in `app/`. The independent
[December check](docs/grading-december.md) is still pending.

The [app guide](app/README.md#model-settings) covers the other models
and private trials. From `app/`, run `npm test` to check the app and
`npm run build` to build it.

## Known limits

- Chess.com reviews can take minutes because the browser searches every position.
- The original v2 benchmark used evaluations from after the move being
  scored. [ADR 022](docs/decisions/022-eval-alignment-defect.md) explains
  why that overstated accuracy. [ADR 018](docs/decisions/018-curve-features-v2.md)
  corrects an earlier comparison of low-rated players under time pressure.
- A screen-reader and keyboard navigation audit is still outstanding.

## Research setup

Run the Python checks from the repository root.

```bash
uv sync --frozen --extra dev
uv run --frozen --extra dev python -m pytest -ra
uv run --frozen --extra dev ruff check research
```

The [study index](docs/README.md) links results, open decisions and
reproduction commands. The app grades moves people played. The earlier
[move-selection experiments](research/scripts/move_selection/) asked
whether it could recommend better moves.

Keep game records, engines and private networks in the ignored `data/`
and `engines/` directories. The [artifact guide](docs/artifacts.md)
lists the exports, test fixtures and study inputs that belong in Git.

## Licence

[GPL-3](LICENSE). The app ships Stockfish compiled to WebAssembly.
