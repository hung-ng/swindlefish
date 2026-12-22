"""Sample lost positions that became escapes and matched lost-position controls."""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

import chess
import chess.pgn
import polars as pl

from swindlefish.data.extract import parse_headers
from swindlefish.data.schema import MATE_CP
from swindlefish.data.stream import iter_games
from swindlefish.delta import pressure
from swindlefish.validation import (
    PRIMARY_MIN_CLOCK_SECONDS,
    PRIMARY_MIN_PRESSURE,
    SECONDARY_MAX_PRESSURE,
)

DEFAULT_SOURCE = "https://database.lichess.org/standard/lichess_db_standard_rated_2025-01.pgn.zst"
LOSING_THRESHOLD_CP = -400

# How close in centipawns two positions must be to count as the same severity.
#
# Without matching, controls are systematically more severe than escapes — the
# primary sample ran -823cp mean against escapes' -524cp, because a merely bad
# position gets saved and a catastrophic one does not. Stockfish's evaluation then
# separates the groups on its own (AUC 0.639 where 0.5 was expected), and any metric
# correlated with evaluation inherits that separation for free. ADR 003 flagged this;
# matching is what makes the AUC half of the gate readable.
#
# Coarse strata are not enough. Bucketing at (-600, -1000, -2000) put 175 of 189
# pairs in a single band and left AUC at 0.591, because within a 200cp-wide bucket
# escapes still sat systematically milder than controls. Pairing each escape with its
# nearest unused control closes that residual gap.
SEVERITY_TOLERANCE_CP = 25.0

# How close in seconds two positions must be on clock advantage (stm_clock minus
# opp_clock) to count as comparable.
#
# ADR 011: severity matching equalised the groups on evaluation and deliberately on
# nothing else, and clock advantage turned out to separate them at AUC 0.808 on its
# own — a single subtraction of two numbers in the PGN, against the full scored
# pipeline's 0.822. Escape rate ran 17% to 81% across its quartiles. Matching on it
# too is what makes a claim about the *position* rather than about the clock.
#
# One second, not the ten that severity's 25cp band might suggest by analogy. Clock
# separates the groups far more strongly than evaluation ever did, so a loose band
# leaves most of it standing. Measured on the scramble pool:
#
#   tolerance   pairs   clock AUC
#      10s       254      0.647
#       5s       197      0.564
#       1s       154      0.507
#     0.5s       121      0.500
#
# 1s is where the confound is effectively gone; halving it again buys 0.007 of AUC
# for a third of the remaining sample.
CLOCK_TOLERANCE_SECONDS = 1.0

_RESULT_TO_WHITE_SCORE = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}


def clock_advantage(row: dict) -> float:
    """Seconds the side to move holds over the opponent."""
    return float(row["stm_clock"]) - float(row["opp_clock"])


def _clock_seconds(comment: str) -> float | None:
    marker = comment.find("[%clk ")
    if marker == -1:
        return None
    try:
        stamp = comment[marker + 6 :].split("]", 1)[0].strip()
        hours, minutes, seconds = stamp.split(":")
        return float(hours) * 3600 + float(minutes) * 60 + float(seconds)
    except (ValueError, IndexError):
        return None


def _eval_cp(comment: str) -> int | None:
    marker = comment.find("[%eval ")
    if marker == -1:
        return None
    token = comment[marker + 7 :].split("]", 1)[0].strip()
    if token.startswith("#"):
        try:
            return MATE_CP if int(token[1:]) > 0 else -MATE_CP
        except ValueError:
            return None
    try:
        return round(float(token) * 100)
    except ValueError:
        return None


def _parse_time_control(time_control: str) -> tuple[float, float] | None:
    if "+" not in time_control:
        return None
    base, _, increment = time_control.partition("+")
    try:
        return float(base), float(increment)
    except ValueError:
        return None


def classify(game_text: str, *, min_rating: int, max_rating: int) -> list[dict]:
    """Extract pre-move lost positions and label their eventual game result."""
    headers = parse_headers(game_text)
    result_tag = headers.get("Result", "")
    if result_tag not in _RESULT_TO_WHITE_SCORE:
        return []
    white_score = _RESULT_TO_WHITE_SCORE[result_tag]

    try:
        white_elo = int(headers["WhiteElo"])
        black_elo = int(headers["BlackElo"])
    except (KeyError, ValueError):
        return []
    if not (min_rating <= white_elo <= max_rating):
        return []
    if not (min_rating <= black_elo <= max_rating):
        return []

    time_control = headers.get("TimeControl", "")
    parsed = _parse_time_control(time_control)
    if parsed is None:
        return []
    base_seconds, increment = parsed

    game = chess.pgn.read_game(io.StringIO(game_text))
    if game is None:
        return []

    board = game.board()
    last_clock = {chess.WHITE: base_seconds, chess.BLACK: base_seconds}
    position_eval_white = _eval_cp(game.comment)
    rows: list[dict] = []

    for ply, node in enumerate(game.mainline()):
        mover = board.turn

        # A node's annotations describe the position *after* its move. Therefore
        # the current pre-move position uses the previous node's eval, while the
        # current node supplies the move played from this FEN. Keeping those one
        # ply apart avoids selecting moves using their own post-move evaluation.
        if position_eval_white is not None:
            stm_eval = position_eval_white if mover == chess.WHITE else -position_eval_white
            stm_result = white_score if mover == chess.WHITE else 1.0 - white_score
            stm_clock = last_clock[mover]
            opp_clock = last_clock[not mover]
            if stm_eval <= LOSING_THRESHOLD_CP:
                rows.append(
                    {
                        "fen": board.fen(),
                        "played_uci": node.move.uci(),
                        "stm_rating": white_elo if mover == chess.WHITE else black_elo,
                        "opp_rating": black_elo if mover == chess.WHITE else white_elo,
                        "stm_clock": float(stm_clock),
                        "opp_clock": float(opp_clock),
                        "base_seconds": base_seconds,
                        "increment": increment,
                        "pressure": pressure(float(stm_clock), base_seconds, increment),
                        "eval_cp": stm_eval,
                        "group": "escape" if stm_result > 0.0 else "control",
                        "time_control": time_control,
                        "ply": ply,
                        "game_id": 0,
                    }
                )

        remaining = _clock_seconds(node.comment)
        if remaining is not None:
            last_clock[mover] = remaining
        position_eval_white = _eval_cp(node.comment)
        board.push(node.move)

    return rows


SEVERITY_DIMENSION = (lambda r: float(r["eval_cp"]), SEVERITY_TOLERANCE_CP)
CLOCK_DIMENSION = (clock_advantage, CLOCK_TOLERANCE_SECONDS)


def match_on_severity(
    rows: list[dict],
    limit: int,
    tolerance: float = SEVERITY_TOLERANCE_CP,
    dimensions: list[tuple] | None = None,
) -> list[dict]:
    """Pair each escape with the nearest unused control across every dimension.

    One-to-one greedy nearest-neighbour matching. Escapes are processed most-severe
    first on the primary dimension, so the scarce deep-losing positions claim their
    partners before the plentiful mild ones compete for them. A pair is kept only if
    **every** dimension lies within its own tolerance; distance is the sum of gaps
    normalised by those tolerances, so no dimension dominates by unit scale.

    Matching necessarily discards rows — an escape with no control near it on all
    dimensions contributes nothing. That cost is the point: the discarded rows are
    exactly the ones a confound rather than the position would have separated.

    ``dimensions`` defaults to severity alone, preserving the ADR 007 behaviour.
    Passing ``[SEVERITY_DIMENSION, CLOCK_DIMENSION]`` also neutralises the clock
    advantage confound that ADR 011 found dominating the position-level signal.
    """
    dims = dimensions or [(lambda r: float(r["eval_cp"]), tolerance)]
    primary = dims[0][0]

    escapes = sorted((r for r in rows if r["group"] == "escape"), key=primary)
    controls = [r for r in rows if r["group"] == "control"]
    used = [False] * len(controls)

    matched: list[dict] = []
    for escape in escapes:
        if len(matched) >= 2 * limit:
            break
        best_index = -1
        best_distance = float("inf")
        for index, control in enumerate(controls):
            if used[index]:
                continue
            distance = 0.0
            for extract, allowed in dims:
                gap = abs(extract(control) - extract(escape))
                if gap > allowed:
                    distance = float("inf")
                    break
                distance += gap / allowed
            if distance < best_distance:
                best_distance = distance
                best_index = index
        if best_index >= 0:
            used[best_index] = True
            matched.append(escape)
            matched.append(controls[best_index])
    return matched


def matches_regime(row: dict, regime: str) -> bool:
    """Whether a sampled row belongs to the requested validation slice."""
    if regime == "all":
        return True
    if regime == "primary":
        return (
            row["pressure"] > PRIMARY_MIN_PRESSURE and row["stm_clock"] > PRIMARY_MIN_CLOCK_SECONDS
        )
    if regime == "secondary":
        return row["pressure"] < SECONDARY_MAX_PRESSURE
    raise ValueError(f"unknown regime {regime!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    parser.add_argument("--limit", type=int, default=400, help="rows per group")
    parser.add_argument("--min-rating", type=int, default=1300)
    parser.add_argument("--max-rating", type=int, default=1700)
    parser.add_argument("--regime", choices=("all", "primary", "secondary"), default="all")
    parser.add_argument("--out", default="data/swindles.parquet")
    parser.add_argument(
        "--no-match",
        action="store_true",
        help="skip severity matching (reproduces the ADR 003 sampling leak)",
    )
    parser.add_argument(
        "--oversample",
        type=float,
        default=3.0,
        help="collect this multiple of --limit per group so matching has a pool",
    )
    parser.add_argument(
        "--match-clock",
        action="store_true",
        help="also match on clock advantage (ADR 011's confound), not just severity",
    )
    args = parser.parse_args()

    # Matching discards unpaired rows, so the pool must exceed the target or the
    # matched output falls short of --limit.
    pool_target = args.limit if args.no_match else int(args.limit * args.oversample)

    collected: dict[str, list[dict]] = {"escape": [], "control": []}
    games_seen = 0
    game_id = 0

    print(f"streaming from {args.source}", file=sys.stderr)
    for game_text in iter_games(args.source):
        games_seen += 1
        rows = classify(game_text, min_rating=args.min_rating, max_rating=args.max_rating)
        rows = [row for row in rows if matches_regime(row, args.regime)]
        if not rows:
            continue
        game_id += 1

        for group in ("escape", "control"):
            matching = [row for row in rows if row["group"] == group]
            if matching and len(collected[group]) < pool_target:
                row = matching[0]
                row["game_id"] = game_id
                collected[group].append(row)
                break

        if all(len(collected[group]) >= pool_target for group in collected):
            break
        if games_seen % 50_000 == 0:
            print(
                f"  {games_seen:,} games -> {len(collected['escape'])} escapes, "
                f"{len(collected['control'])} controls",
                file=sys.stderr,
            )

    rows = collected["escape"] + collected["control"]
    if not rows:
        raise SystemExit("no qualifying positions found")

    pooled = len(rows)
    dimensions = [SEVERITY_DIMENSION]
    if args.match_clock:
        dimensions.append(CLOCK_DIMENSION)
    if not args.no_match:
        rows = match_on_severity(rows, args.limit, dimensions=dimensions)
        if not rows:
            raise SystemExit("no matched pairs found")

    frame = pl.DataFrame(rows)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(out_path, compression="zstd")

    escapes = frame.filter(pl.col("group") == "escape")
    controls = frame.filter(pl.col("group") == "control")
    print(f"escapes: {escapes.height:,}")
    print(f"controls: {controls.height:,}")
    print(f"games streamed: {games_seen:,}")
    if not args.no_match:
        print(f"pooled before matching: {pooled:,}")
        matched_on = "severity + clock advantage" if args.match_clock else "severity"
        print(f"\nbalance after matching on {matched_on}:")
        print(f"  {'group':<10}{'n':>6}{'eval median':>13}{'eval mean':>11}{'clock adv':>11}")
        for name, group in (("escape", escapes), ("control", controls)):
            advantage = (group["stm_clock"] - group["opp_clock"]).mean()
            print(
                f"  {name:<10}{group.height:>6}"
                f"{group['eval_cp'].median():>13.0f}{group['eval_cp'].mean():>11.0f}"
                f"{advantage:>11.1f}"
            )
    print(f"written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
