# Swindlefish v6.1 evaluation plan

Recorded before looking at November results. December remains reserved.
All score comparisons use the expected points for the side to move.
The label is 1, 0.5 or 0. Use log loss, paired changes with approximate
95% intervals clustered by game and the worst calibration error in ten
equal-frequency groups. Also report draws, flagging and live forecasts.
The three-point calibration threshold is a release check, not a training target.

## Data and selection

- Use January through August for fitting, September for calibration,
  and October for development. Keep all frozen v4, v5 and v6 exports.
- Repeat v6 with classical Stockfish on the same 256,000 games and
  up to eight positions per game. At fixed model settings compare up to
  four positions per game on that sample and on 512,000 games. This
  compares more games at fixed sampling density and at roughly equal
  total positions. Both samples cover the same months.
- Fit positive-slope calibration on the broad September sample. Test a
  second monotone adjustment for extreme forecasts, short clocks and
  rating differences. Compare it with a version adapted to September
  depth-12 inputs. Select the model and calibration by average loss across
  the same 800 October games under classical depth-6 and depth-12
  searches. Give each depth equal weight. Report the unselected options.
- Select the experimental score candidate before the fresh test.
  The decision to enable it by default is separate. No analysis tag,
  played move, game result or later clock enters a pre-move forecast.
- November uses eight different archive windows at phase 0.19837.
  Compare against all previously sampled November IDs. Use 4,000 games
  at depth 6, the first 1,600 at depth 12 and the first 800 for paired
  classical and NNUE inputs at depth 12. Use the same current and
  historical positions at both depths. The largest sample measures
  breadth. The deeper classical sample is the main check for the app.
  Keep the actual browser worker benchmark separate from native scoring.
- Treat the comparison split by analysis tags as a selection diagnostic.
  Report performance on large rating gaps and under clock pressure even
  if those groups are too small to resolve differences.

## Human decisions

- Fit the new move predictor on training months, choose it on September,
  and evaluate it on new November games. Check candidate coverage and
  compare with the existing compact policy and full Maia.
- For the combined score, search the position and the reply after the
  engine's top candidate, independent of what was played. Estimate risk
  for each side. Compare with a score-only recalibration and controls
  that see the extra engine searches. Fit on September positions, then
  report October and fresh November. Keep the combined score out of the
  default review path pending independent evidence and a latency check.

Intervals condition on fitted models. Recurring players, clustered time
windows and multiple exploratory comparisons limit their interpretation.
