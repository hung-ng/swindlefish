# Follow-up study plan

Recorded before analyzing the new replay results. V6.1 remains frozen.
Keep the published curve and evaluator unchanged. Do not access December
data or modify the existing December drivers.

## Complete reviews

Use the first 16 eligible games after the first 500 in each of the eight
November windows at phase 0.19837. Earlier experiments used the first
500, and the clock study uses games after the first 1,250. Pick the
reviewed side from a salted hash of the game ID. Keep every game, even
very short games and games with analysis tags. Store local results only.

Run the production lazy review in Chromium, including the PGN parser,
clock readings, history, candidate searches and grading. Record the
initial review, a view after two searches, halfway and after the final
position. Use one line for the other player's moves and the final state,
and up to 20 for the reviewed player. Use Stockfish 16 depth 12, the
single-threaded worker and an in-memory cache. Check every result
against the game and the intended search width. Treat incomplete games
as errors that require investigation.

The primary comparison is v6.1 against v6 with classical evaluation
on all played turns after the initial position. Report paired expected
points log loss with equal weight per game and a 95% interval clustered
by game. Also give each turn equal weight, break out the two search
widths, measure calibration and compare the other frozen curves.
Exclude the opening position because its separate pregame prior has
no move history. The final board can affect grades but has no played
move. A timeout model needs a separate all-turn sample with the final
unplayed turns included.

Compare NNUE on the first two games per window. That subset checks the
deployment and measures costs. It is too small for a release decision.
Separate throughput under concurrent workloads from an isolated timing
check. Additional replay samples are exploratory and stay separate.

## Human moves and time pressure

Run a compact in-browser policy with the same legal candidate inputs
as the frozen research policy. Check parity before interpreting timing
or accuracy. Keep risk and likely moves separate from grades. Test
whether full Maia can run locally and match the reference. Do not ship
private game records or third-party weight files in the app.

For the final seconds use earlier months for fitting and selection,
and a fresh, disjoint November sample for evaluation. Compare Brier
score and log loss with frozen v6.1. Check behavior at three seconds
and on either side of the threshold. No model selection uses December.
