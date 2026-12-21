"""Offline regressions for later games, time controls and the mobile worker benchmark."""

import json
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import extension_arena as arena
import extension_browser as browser
import extension_clocks as clocks
import extension_later as later
import extension_pack as pack
from extension_verify import overlap
from search_depth11 import sha


def fixture():
    return dict(
        arenaTour={"id": "MawiPAur"},
        variant="standard",
        rated=True,
        status="resign",
        clock=dict(initial=60, increment=0),
        createdAt=1797849020000,
        id="game0001",
        players={s: dict(user={"id": s}, rating=1700) for s in ("white", "black")},
        moves="e4 e5 Nf3 Nc6",
        clocks=[6003, 6003, 5861, 5620, 5210],
    )


def test_ignore_the_unplayed_clock_without_removing_resignations():
    raw = fixture()
    a = arena.parse(raw, "MawiPAur")
    assert a["clock"] == [60, 60, 59, 56]
    assert a == arena.parse(raw | {"clocks": raw["clocks"][:-1]}, "MawiPAur")
    assert arena.parse(raw | {"clocks": raw["clocks"][:-2]}, "MawiPAur") is None
    assert arena.parse(raw | {"clocks": [3000, 6000, 2810, 5620]}, "MawiPAur") is None
    assert arena.parse(raw | {"status": "started"}, "MawiPAur") is None
    raw["players"]["black"]["user"]["title"] = "BOT"
    assert arena.parse(raw, "MawiPAur") is None


def test_reject_out_of_sample_games():
    with pytest.raises(ValueError, match="month"):
        arena.parse(fixture() | {"createdAt": 0}, "MawiPAur")
    with pytest.raises(ValueError, match="tournament"):
        arena.parse(fixture(), "ksyu5U1j")
    with pytest.raises(ValueError, match="time control"):
        arena.parse(fixture() | {"clock": dict(initial=120, increment=0)}, "MawiPAur")


def test_later_overlap_matches_normalized_ids_and_requires_the_grading_roster():
    games = [dict(site="https://lichess.org/abcdefgh")]
    ids = {arena.identity("https://lichess.org/game/abcdefgh")}
    assert overlap(games, sha(games), ids) == 1
    assert overlap(games, sha(games), set()) == 0
    with pytest.raises(ValueError, match="roster"):
        overlap(games, sha([]), ids)


def test_boundaries_partition_time_and_rating():
    f = pl.DataFrame(
        {
            "stm_rating": [1499, 1499, 1500, 1899, 1900, 2200],
            "base_seconds": [179, 180, 179, 180, 179, 180],
        }
    )
    assert clocks.bands(f).tolist() == list(range(6))


def test_refits_hold_the_baseline_logit_and_respect_clock_direction():
    rng = np.random.default_rng(1)
    x = rng.random((180, 3))
    fitted = clocks.fit(x, rng.random(180), np.arange(180) % 6)
    for z, own, other in [
        fitted["pooled"],
        *[m["coefficients"] for m in fitted["groups"].values()],
    ]:
        assert z == 1
        assert -1 <= own <= 0 <= other <= 1
    with pytest.raises(ValueError, match="stratum"):
        clocks.fit(x, rng.random(180), np.zeros(180))


@pytest.mark.parametrize("axis", [0, 1])
def test_packing_handles_zero_channels_and_signed_extremes(axis):
    x = np.array([[0, 0, 0], [0, -2, 0.3], [0, 0.02, 0.01]], dtype=np.float32)
    q, scale = pack.encode(x, axis)
    assert q.dtype == np.int8 and scale.dtype == np.float32
    assert (scale > 0).all()
    s = np.expand_dims(scale, 1 - axis)
    assert (abs(q * s - x) <= 0.5001 * s).all()


def test_require_complete_repeatable_measurements():
    runs = [
        dict(
            variant=browser.VARIANTS[(j + 2 * i) % 5],
            picks=["e2e4"] * 51,
            bytes=1024,
            cold=40,
            p50=i + 1,
            p95=i + 2,
        )
        for i in range(3)
        for j in range(5)
    ]
    data = dict(runs=runs, isolated=True)
    summary, _ = browser.summarize(data)
    assert summary["models"]["original"]["p50"] == 2
    with pytest.raises(ValueError, match="Incomplete"):
        browser.summarize(data | {"runs": runs[:-1]})
    runs[-1]["picks"][0] = "a2a4"
    with pytest.raises(ValueError, match="Inconsistent"):
        browser.summarize(data)


def test_search_resume_rejects_engine_settings_and_damaged_rows(tmp_path):
    path = tmp_path / "event.json"
    key = dict(engine="binary", classical=dict(depth=12), games="sample")
    record = dict(source=key, rows=[1, 2], checksum=sha([1, 2]))
    path.write_text(json.dumps(record))
    assert arena.read_search(path, key) == [1, 2]
    for change in [dict(engine="other"), dict(classical=dict(depth=11)), dict(games="other")]:
        with pytest.raises(ValueError, match="Stale"):
            arena.read_search(path, key | change)
    path.write_text(json.dumps(record | dict(rows=[2, 1])))
    with pytest.raises(ValueError, match="damaged"):
        arena.read_search(path, key)


def test_replay_checks_actual_assets_and_output(tmp_path, monkeypatch):
    source = {"network": "original"}
    monkeypatch.setattr(later, "sources", lambda: source)
    path = tmp_path / "predictions.json"
    monkeypatch.setattr(later, "CACHE", path)
    path.write_text("{}")
    stamp = tmp_path / "replay.json"
    stamp.write_text(json.dumps(dict(inputs=source, output=arena.digest(path))))
    assert later.check_reference() == arena.digest(stamp)
    source["network"] = "replaced"
    with pytest.raises(ValueError, match="Stale"):
        later.check_reference()
    source["network"] = "original"
    path.write_text("[]")
    with pytest.raises(ValueError, match="Stale"):
        later.check_reference()
