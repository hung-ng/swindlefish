"""Tests for `scripts/reproduce_alignment.py` (Plan 001 step 1)."""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
import zstandard as zstd

from scripts import extract_dataset
from scripts.reproduce_alignment import (
    ResourceLimitExceeded,
    SkipObserver,
    common_split_masks,
    cross_check,
    match_games,
    new_filter_skip,
    observed_build,
    realign_v1,
    tolerance_verdict,
)

GAME = """[Event "Rated Blitz game"]
[Site "https://lichess.org/repro-a"]
[Result "0-1"]
[WhiteElo "2259"]
[BlackElo "2257"]
[TimeControl "180+2"]
[Termination "Normal"]

1. d4 { [%eval 0.17] [%clk 0:03:00] } 1... d5 { [%eval 0.24] [%clk 0:02:58] } \
2. Nc3 { [%eval -0.07] [%clk 0:02:55] } 2... Nf6 { [%eval 0.0] [%clk 0:02:50] } 0-1"""

ABANDONED = GAME.replace('[Termination "Normal"]', '[Termination "Abandoned"]')
BOT = GAME.replace('[WhiteElo "2259"]', '[WhiteElo "2259"]\n[BlackTitle "BOT"]')
UNANALYSED = (
    GAME.replace("[%eval 0.17] ", "")
    .replace("[%eval 0.24] ", "")
    .replace("[%eval -0.07] ", "")
    .replace("[%eval 0.0] ", "")
)
ABANDONED_UNANALYSED = UNANALYSED.replace('[Termination "Normal"]', '[Termination "Abandoned"]')


def test_new_filter_skip_names_the_filter_that_drops_an_old_eligible_game():
    assert new_filter_skip(GAME) is None
    assert new_filter_skip(ABANDONED) == "termination"
    assert new_filter_skip(BOT) == "bot"
    # Neither version would have used an unanalysed game, so no new filter skipped it.
    assert new_filter_skip(ABANDONED_UNANALYSED) is None
    # Termination is checked first, as in the extractor.
    assert new_filter_skip(BOT.replace("Normal", "Rules infraction")) == "termination"


def _archive(tmp_path: Path, games: list[str]) -> str:
    archive = tmp_path / "games.pgn.zst"
    archive.write_bytes(zstd.ZstdCompressor().compress("\n\n".join(games).encode()))
    return str(archive)


def test_observed_build_writes_exactly_what_build_writes(tmp_path):
    source = _archive(tmp_path, [ABANDONED, BOT, GAME, UNANALYSED, GAME])
    plain = tmp_path / "plain.parquet"
    observed = tmp_path / "observed.parquet"

    plain_stats = extract_dataset.build(source, 4, plain, flush_every=2)
    observer = SkipObserver(disk_path=tmp_path, check_every=1, min_free_disk_bytes=0)
    observed_stats = observed_build(source, 4, observed, 2, observer)

    assert pl.read_parquet(plain).equals(pl.read_parquet(observed))
    assert observed_stats["games_used"] == plain_stats["games_used"] == 2
    # build stops after the game that crosses the boundary, so the stream is not drained.
    assert observer.games == observed_stats["games_seen"] == 5
    assert dict(observer.skips) == {"termination": 1, "bot": 1}
    assert dict(observer.skipped_terminations) == {"Abandoned": 1}
    assert observer.skipped_eval_comments["bot"] == 4
    # The module-level stream is restored afterwards.
    assert extract_dataset.iter_games.__module__ == "swindlefish.data.stream"


def test_observer_aborts_above_the_memory_limit(tmp_path):
    source = _archive(tmp_path, [GAME, GAME])
    observer = SkipObserver(
        disk_path=tmp_path, check_every=1, max_rss_bytes=1, min_free_disk_bytes=0
    )
    with pytest.raises(ResourceLimitExceeded):
        observed_build(source, 100, tmp_path / "x.parquet", 2, observer)
    assert extract_dataset.iter_games.__module__ == "swindlefish.data.stream"


def _v1_rows(game_id, plies, evals, mates=None):
    n = len(plies)
    return pl.DataFrame(
        {
            "game_id": [game_id] * n,
            "eval_cp": evals,
            "is_mate": mates or [0] * n,
            "stm_rating": [1500 if p % 2 == 0 else 1600 for p in plies],
            "opp_rating": [1600 if p % 2 == 0 else 1500 for p in plies],
            "stm_clock": [180.0 - p for p in plies],
            "opp_clock": [180.0 - p for p in plies],
            "ply": plies,
            "base_seconds": [180] * n,
            "increment": [0] * n,
            "result": [1.0 if p % 2 == 0 else 0.0 for p in plies],
        },
        schema_overrides={
            "game_id": pl.Int32,
            "eval_cp": pl.Int32,
            "is_mate": pl.Int8,
            "ply": pl.Int16,
            "stm_clock": pl.Float32,
            "opp_clock": pl.Float32,
        },
    )


def test_realign_v1_takes_the_previous_row_negated_and_needs_the_previous_ply():
    old = _v1_rows(1, [0, 1, 2, 4, 5], [30, -20, 50, 70, -10])
    aligned = realign_v1(old)
    # Ply 0 has no predecessor; ply 4 follows ply 2, not ply 3, so it is dropped.
    assert aligned["ply"].to_list() == [1, 2, 5]
    assert aligned["pre_eval"].to_list() == [-30, 20, -70]


def test_cross_check_matches_games_and_confirms_the_one_ply_shift():
    plies = list(range(0, 16))
    old_evals = [10 * (p + 1) * (-1) ** p for p in plies]
    old = pl.concat([_v1_rows(7, plies, old_evals)])
    # Version 2: row p carries old row p-1's eval, negated; no ply 0.
    new = _v1_rows(3, plies[1:], [-e for e in old_evals[:-1]])

    result = cross_check(old, new, n_games=3)

    assert result["matched_games"] == 1
    assert result["rows_compared"] == 15
    assert result["rows_flipped"] == 15
    assert result["games"][0]["old_game_id"] == 7
    assert result["games"][0]["new_game_id"] == 3


def test_cross_check_reports_unshifted_evals_as_not_flipped():
    plies = list(range(0, 16))
    evals = [10 * (p + 1) for p in plies]
    old = _v1_rows(7, plies, evals)
    new = _v1_rows(3, plies[1:], evals[1:])  # misaligned copy: same eval at same ply
    result = cross_check(old, new)
    assert result["rows_flipped"] == 0


def test_tolerance_verdict_is_inclusive_at_the_bar():
    assert tolerance_verdict(0.58052, 0.58002)["pass"] is True
    assert tolerance_verdict(0.58053, 0.58002)["pass"] is False
    assert tolerance_verdict(0.57951, 0.58002)["pass"] is False


def test_common_split_holds_out_the_same_games_in_both_corpora():
    plies = list(range(0, 16))
    olds, news = [], []
    for k in range(10):
        evals = [10 * (p + k + 1) for p in plies]
        # Distinct ratings per game keep fingerprints unique; new ids are renumbered.
        o = _v1_rows(100 + k, plies, evals).with_columns(stm_rating=pl.lit(1000 + k))
        n = _v1_rows(k + 1, plies[1:], [-e for e in evals[:-1]]).with_columns(
            stm_rating=pl.lit(1000 + k)
        )
        olds.append(o)
        news.append(n)
    old, new = pl.concat(olds), pl.concat(news)
    pairs = match_games(old, new)
    assert pairs.height == 10

    old_m, new_m = common_split_masks(realign_v1(old), new, pairs)
    old_test = set(old_m.filter("is_test")["game_id"].unique().to_list())
    new_test = set(new_m.filter("is_test")["game_id"].unique().to_list())
    mapped = set(pairs.filter(pl.col("old_game_id").is_in(list(old_test)))["new_game_id"].to_list())
    assert len(old_test) == 2
    assert new_test == mapped
