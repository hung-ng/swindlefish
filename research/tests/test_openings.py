"""Small deterministic checks for the independent opening study."""

import json
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from scipy.special import logit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import opening_continuity as continuity
import opening_fit as model
import opening_followup as followup
import opening_replay as replay
import opening_sample as archive
import opening_score as score
import opening_search as book


def test_reports_cover_each_opening_group_color_and_history_comparison():
    path = Path(__file__).resolve().parents[2] / "docs/opening-results.json"
    results = json.loads(path.read_text())
    for key in ("november", "confirm"):
        panel = results[key]
        for partition in [("common", "tail", "prefix"), ("white", "black")]:
            turns = sum(panel["splits"][name]["turns"] for name in partition)
            assert turns == panel["main"]["turns"]
        for sample in panel["transfer"].values():
            for contrast in ("pace_vs_pooled", "popularity_vs_pace", "experience_vs_activity"):
                a, b = contrast.split("_vs_")
                delta = sample["loss"][a][0] - sample["loss"][b][0]
                assert sample["contrasts"][contrast][0] == pytest.approx(delta, abs=1e-12)


def test_game_clock_prefix_keeps_the_tagged_move():
    pgn = """[Event "Rated Blitz game"]
[Site "https://lichess.org/random"]
[UTCDate "2026.11.10"]
[White "First"]
[Black "Second"]
[WhiteElo "1812"]
[BlackElo "1789"]
[Result "1-0"]
[Termination "Normal"]
[TimeControl "180+0"]

1. e4 { [%clk 0:03:00] } e5 { [%clk 0:03:00] }
2. Nf3! { [%eval 0.17] [%clk 0:02:52] } Nc6 { [%clk 0:02:56] } 1-0"""
    row = archive.extract(pgn, "2026-11", 3)
    assert row[10:] == ("e4 e5 Nf3", 180, 180, 172)
    live = archive.extract(pgn, "2026-11", 5, sample="return")
    assert live[10:] == ("e4 e5 Nf3", 180, 180, 172, None, None)
    assert archive.extract(pgn.replace("180+0", "180+5"), "2026-11", 3) is None
    with pytest.raises(ValueError, match="month"):
        archive.extract(pgn, "2026-10", 3)


def test_opening_book_preserves_ancestry_and_excludes_unseen_exit_parents():
    counts = {3: {"e4 e5 Nf3": 100}, 4: {}, 5: {}, 6: {"e4 c5 Nf3 d6 d4 cxd4": 20}}
    selected = book.choose(counts, ["e4 c5 Nf3 d6 d4 cxd4 Nxd4", "a b c d e f g"])
    assert selected["e4 c5"] == "prefix"
    assert selected["e4 c5 Nf3 d6 d4 cxd4 Nxd4"] == "exit"
    assert "a" not in selected


def test_exposure_is_same_color_and_cannot_see_the_next_move():
    prior = pl.DataFrame(
        {
            "white": ["a", "a", "b"],
            "black": ["b", "b", "a"],
            "line": ["e4 e5 Nf3 Nc6", "e4 e5 Nf3 d6", "e4 e5 Nf3 Nc6"],
        }
    )
    f = pl.DataFrame(
        {
            "n": [3, 4, 4],
            "opening": ["e4 e5 Nf3", "e4 e5 Nf3 Nc6", "e4 e5 Nf3 Nc6"],
            "mover": ["a", "b", "c"],
            "opponent": ["b", "a", "b"],
        }
    )
    out = model.prior_counts(f, prior)
    assert out["mover_line"].to_list() == [2, 1, 0]
    assert out["opponent_line"].to_list() == [2, 1, 1]
    assert out["mover_games"].to_list() == [2, 2, 0]


def test_small_lines_shrink_more_and_missing_lines_use_the_cell_estimate():
    x = np.array(["small"] * 4 + ["big"] * 400)
    y = np.tile([1.0, 1.0, 1.0, 0.0], 101)
    raw = model.shifts(np.zeros(len(x)), y, x, 0)
    pooled = model.shifts(np.zeros(len(x)), y, x, 50)
    assert raw["big"] == pytest.approx(logit(0.75))
    assert 0 < pooled["small"] < pooled["big"] < raw["big"]
    f = pl.DataFrame({"cell": ["3/true"], "line": ["absent"]})
    m = {"overall": {"3/true": 0.02}, "pooled": pooled}
    assert model.offsets(f, m, "pooled")[0] == 0.02


def test_taper_limits_point_changes_on_both_sides_and_reduces_them_at_edges():
    plies = np.array([3, 4, 5, 6])
    p = np.full(4, 0.5)
    small = model.taper(p, np.full(4, 0.04), plies)
    np.testing.assert_allclose(logit(small), [0.02, 0.03, 0.03, 0.02])
    large = model.taper(p, np.array([1.5, -1.5, 1.5, -1.5]), plies)
    np.testing.assert_allclose(large, [0.52, 0.48, 0.52, 0.48])


def test_exit_needs_a_supported_parent_and_stops_at_first_departure():
    moves = "e4 e5 Nf3 Nc6 Bb5 a6 Ba4"
    book = {" ".join(moves.split()[:n]) for n in range(3, 8)}
    assert replay.first_exit(moves, book) == moves
    assert replay.first_exit("e4 e5 Nf3 Nf6 Nxe5 d6", book) == "e4 e5 Nf3 Nf6"
    assert replay.first_exit("e4 e5 Nf3 Nc6", book) is None
    assert replay.first_exit("d4 d5 c4 e6", book) is None
    assert replay.first_exit("e4 c5 Nf3", {"e4"}, start=1) == "e4 c5"
    assert replay.first_exit("d4 d5 c4", {"e4"}, start=1) is None


def test_eligibility_stops_at_the_first_missing_or_impossible_clock():
    rows = pl.DataFrame(
        dict(
            inc=[0, 0, 2, 0],
            c1=[180] * 4,
            c2=[180] * 4,
            c3=[181, 178, 182, 179],
            c4=[179, None, 182, 180],
        )
    )
    assert rows.select(replay.valid_through(3)).to_series().to_list() == [False, True, True, True]
    assert rows.select(replay.valid_through(4)).to_series().to_list() == [False, False, True, True]


def test_weighting_is_by_game_or_turn_and_rematches_do_not_change_the_mean():
    f = pl.DataFrame(
        dict(
            game=[1, 1, 1, 2],
            window=[1, 1, 1, 2],
            white=["a", "a", "a", "b"],
            black=["b", "b", "b", "a"],
        )
    )
    g = score.groups(f)
    assert len(set(g[-1])) == 1
    assert score.paired(np.array([1.0, 1.0, 1.0, -1.0]), g)[0] == pytest.approx(0.5)
    assert score.paired(np.array([1.0, 1.0, 1.0, -1.0]), g, True)[0] == pytest.approx(0)


def test_swings_flip_perspective_and_cannot_cross_game_boundaries():
    raw = pl.DataFrame(
        {
            "game": [1, 1, 2, 2],
            "n": [2, 7, 2, 7],
            "p": [0.45, 0.55, 0.6, 0.4],
            "cost": [0.0] * 4,
            "base": [180] * 4,
            "inc": [0] * 4,
        }
    )
    f = pl.DataFrame(
        {
            "game": [1] * 4 + [2] * 4,
            "n": [3, 4, 5, 6] * 2,
            "p": [0.55, 0.45] * 2 + [0.4, 0.6] * 2,
            "cost": [0.0] * 8,
        }
    )
    f = f.with_columns(
        *(pl.col("p").alias(k) for k in ["pooled", "half", "combined", "smooth", "shared"])
    )
    out = score.transitions(raw, f)
    assert all(s["turns"] == 2 and s["swings"]["p"]["mean_abs"] == 0 for s in out.values())
    with pytest.raises(ValueError, match="Missing intermediate"):
        score.transitions(raw, f.slice(1))


def test_updates_are_bounded_in_white_and_black_perspective_and_reset_each_game():
    rng = np.random.default_rng(42)
    n = np.tile(np.arange(7), 50)
    p = rng.uniform(0.15, 0.85, size=len(n))
    target = p + rng.uniform(-0.02, 0.02, size=len(n))
    out = continuity.limit_updates(p, target, n, 1, 6)
    assert np.all(out[n == 0] == p[n == 0])
    assert np.max(abs(out - p)) <= 0.02 + 1e-12

    def changes(scores):
        white = np.where(n % 2 == 0, 1 - scores, scores)
        return np.diff(white.reshape(-1, 7), axis=1)

    ratio = changes(out) / changes(p)
    assert ratio.min() >= 0.5 - 1e-10
    assert ratio.max() <= 1 + 1e-10
    for stop in range(1, 8):
        short = continuity.limit_updates(p[:stop], target[:stop], n[:stop], 1, 6)
        np.testing.assert_array_equal(out[:stop], short)


def test_flat_positions_cannot_move_and_delayed_start_leaves_earlier_scores_alone():
    p = np.array([0.5, 0.5, 0.5, 0.56])
    target = np.array([0.5, 0.51, 0.48, 0.54])
    for start in (1, 3):
        out = continuity.limit_updates(p, target, np.arange(4), start, 6)
        np.testing.assert_allclose(out, [0.5, 0.5, 0.5, 0.54])


def test_exit_compares_with_the_previous_corrected_side_and_counts_new_crossings():
    keys = {"id": ["1"], "white": ["a"], "black": ["b"]}
    before = pl.DataFrame({**keys, "n": [1], "p": [0.54], "adjusted": [0.56]})
    after = pl.DataFrame({**keys, "n": [2], "p": [0.5]})
    names = ["p", "adjusted"]
    exit_turn = continuity.exit_steps(before, after, names)
    assert exit_turn["n"][0] == 2
    stats = continuity.swings(exit_turn, names)["scores"]
    assert stats["p"]["over_five"] == 0
    assert stats["adjusted"]["mean_abs"] == pytest.approx(6)
    assert stats["adjusted"]["new"] == 1
    with pytest.raises(ValueError, match="Missing final"):
        continuity.exit_steps(before, after.with_columns(n=pl.lit(4)), names)


def test_return_cannot_grow_or_restart_a_correction():
    rng = np.random.default_rng(84)
    previous, p = rng.uniform(0.05, 0.95, (2, 500))
    delta = rng.uniform(-0.02, 0.02, len(p))
    out = continuity.bounded_step(previous, p, previous + delta, p)
    gap = out - p
    assert np.all(abs(gap) <= abs(delta) + 1e-12)
    # The sign flips with the side to move until the difference vanishes.
    assert np.all(gap * delta <= 1e-12)
    np.testing.assert_allclose(continuity.bounded_step(previous, p, previous, p), p)
    original = p - (1 - previous)
    corrected = out - (1 - (previous + delta))
    assert np.all(abs(corrected) <= abs(original) + 1e-12)
    assert np.all(corrected * original >= -1e-12)


def test_selection_disqualifies_one_new_swing_or_a_loss_in_either_panel():
    def panel():
        names = continuity.METHODS
        return {
            "main": {"turns": 12, "vs_base": {k: {"loss": [-1]} for k in names}},
            "later": {"vs_base": {k: {"loss": [-1]} for k in names}},
            "steps": {"scores": {k: {"new": 0} for k in names}},
        }

    a, b = panel(), panel()
    a["main"]["vs_base"]["early"]["loss"] = [-100]
    b["steps"]["scores"]["early"]["new"] = 1
    a["later"]["vs_base"]["late_entry"]["loss"] = [0]
    b["main"]["vs_base"]["early_entry"]["loss"] = [1]
    a["main"]["vs_base"]["late_bounded"]["loss"] = [-2]
    choice, eligible = continuity.choose({"a": a, "b": b})
    assert choice == "late_bounded"
    assert eligible == ["early_bounded", "late_bounded"]


def test_weighted_loss_includes_games_with_no_match_and_counts_the_exit_once():
    source = pl.DataFrame(
        dict(
            id=["a", "b", "c"], white=["w1", "w2", "w3"], black=["b1", "b2", "b3"], window=[0, 1, 2]
        )
    )
    active = source[:2].with_columns(p=pl.lit(0.5), new=pl.lit(0.6), y=pl.lit(1))
    after = source[:1].with_columns(p=pl.lit(0.5), gradual=pl.lit(0.49), y=pl.lit(1))
    result = followup.totals(source, active, "new", after)
    assert result["games"] == 3
    assert result["opening"][0] == pytest.approx(2 * np.log(0.5 / 0.6) / 3)
    assert result["after"][0] == pytest.approx(64 * np.log(0.5 / 0.49) / 3)
    assert result["total"][0] == pytest.approx(result["opening"][0] + result["after"][0])


def test_search_cache_fills_only_the_missing_review_width(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    fen = book.chess.STARTING_FEN
    searched = []

    def search(engine, position, width, mode, legal, depth):
        assert position == fen and mode == "classical" and depth == 12
        searched.append(width)
        return [width], 0

    monkeypatch.setattr(book, "ROOT", tmp_path)
    monkeypatch.setattr(book, "digest", lambda _: "engine")
    monkeypatch.setattr(book, "Search", lambda _: nullcontext(SimpleNamespace(send=lambda _: None)))
    monkeypatch.setattr(book, "search", search)
    monkeypatch.setattr(book, "convert", lambda x: x)
    for width in [20, 20]:
        assert book.evaluate([fen], 1, widths={fen: {width}})[fen] == [None, [20]]
    assert book.evaluate([fen], 1)[fen] == [[1], [20]]
    assert searched == [20, 1]
