"""Tests for the dataset writer in `scripts/extract_dataset.py`."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import polars as pl
import pytest
import zstandard as zstd

from swindlefish.data.extract import extract_positions

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from extract_dataset import (  # noqa: E402
    DATASET_SCHEMA_VERSION,
    MONTH_GAME_ID_STRIDE,
    ResourceLimitExceeded,
    build,
    build_months,
    month_game_id_offset,
    sample_plies,
)

GAME = """[Event "Rated Blitz game"]
[Site "https://lichess.org/dataset-a"]
[Result "0-1"]
[WhiteElo "2259"]
[BlackElo "2257"]
[TimeControl "180+2"]
[Termination "Normal"]

1. d4 { [%eval 0.17] [%clk 0:03:00] } 1... d5 { [%eval 0.24] [%clk 0:02:58] } \
2. Nc3 { [%eval -0.07] [%clk 0:02:55] } 2... Nf6 { [%eval 0.0] [%clk 0:02:50] } 0-1"""

ABANDONED = GAME.replace('[Termination "Normal"]', '[Termination "Abandoned"]')
BOT = GAME.replace('[WhiteElo "2259"]', '[WhiteElo "2259"]\n[WhiteTitle "BOT"]')


def _archive(tmp_path: Path) -> str:
    archive = tmp_path / "games.pgn.zst"
    text = "\n\n".join([ABANDONED, BOT, GAME])
    archive.write_bytes(zstd.ZstdCompressor().compress(text.encode()))
    return str(archive)


def test_build_writes_aligned_rows_with_termination_and_version(tmp_path):
    out = tmp_path / "positions.parquet"
    stats = build(_archive(tmp_path), limit_positions=100, out_path=out, flush_every=2)
    frame = pl.read_parquet(out)

    assert stats["games_seen"] == 3
    assert stats["games_used"] == 1
    assert frame["ply"].to_list() == [1, 2, 3]
    assert frame["eval_cp"].to_list() == [-17, 24, 7]
    assert frame["termination"].to_list() == ["Normal"] * 3
    assert frame["schema_version"].to_list() == [DATASET_SCHEMA_VERSION] * 3
    assert "fen" not in frame.columns
    assert "move_uci" not in frame.columns


def test_build_include_fen_adds_replay_columns(tmp_path):
    out = tmp_path / "positions.parquet"
    build(_archive(tmp_path), limit_positions=100, out_path=out, flush_every=2, include_fen=True)
    frame = pl.read_parquet(out)

    assert frame["move_uci"].to_list() == ["d7d5", "b1c3", "g8f6"]
    assert frame["fen"].null_count() == 0
    assert frame["fen"][0].endswith(" b KQkq - 0 1")


# --- Plan 001 step 3: sampling, per-month output, skip counts, fast-path check ----

UNANALYSED = """[Event "Rated Blitz game"]
[Site "https://lichess.org/dataset-u"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]
[Termination "Normal"]

1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:02:58] } 1-0"""

# Twenty full moves of a real opening, each with an eval and a clock: 39 eligible
# plies, enough that keeping 8 is a real choice.
_LONG_MOVES = [
    "e4",
    "e5",
    "Nf3",
    "Nc6",
    "Bb5",
    "a6",
    "Ba4",
    "Nf6",
    "O-O",
    "Be7",
    "Re1",
    "b5",
    "Bb3",
    "d6",
    "c3",
    "O-O",
    "h3",
    "Nb8",
    "d4",
    "Nbd7",
    "c4",
    "c6",
    "cxb5",
    "axb5",
    "Nc3",
    "Bb7",
    "Bg5",
    "b4",
    "Nb1",
    "h6",
    "Bh4",
    "c5",
    "dxe5",
    "Nxe4",
    "Bxe7",
    "Qxe7",
    "exd6",
    "Qf6",
    "Nbd2",
    "Nxd6",
]


def _long_game(site: str) -> str:
    parts = []
    for ply, san in enumerate(_LONG_MOVES):
        number = f"{ply // 2 + 1}." if ply % 2 == 0 else f"{ply // 2 + 1}..."
        seconds = 180 - ply
        clock = f"0:0{seconds // 60}:{seconds % 60:02d}"
        parts.append(f"{number} {san} {{ [%eval 0.{ply % 10}] [%clk {clock}] }}")
    headers = GAME.split("\n\n")[0].replace("https://lichess.org/dataset-a", site)
    return headers + "\n\n" + " ".join(parts) + " 0-1"


def _write(tmp_path: Path, name: str, games: list[str]) -> str:
    archive = tmp_path / name
    archive.write_bytes(zstd.ZstdCompressor().compress("\n\n".join(games).encode()))
    return str(archive)


def _expected_plies(site: str, plies: list[int], n: int, seed: int) -> list[int]:
    """The plan's rule, written out: the n lowest sha256(Site:ply:seed), in ply order."""

    def key(ply: int) -> bytes:
        return hashlib.sha256(f"{site}:{ply}:{seed}".encode()).digest()

    return sorted(sorted(plies, key=key)[:n])


class TestSamplePlies:
    def test_keeps_the_n_lowest_hashes_in_ply_order(self):
        site = "https://lichess.org/sampleAA"
        records = extract_positions(_long_game(site))
        plies = [r.ply for r in records]
        assert len(plies) == 39

        kept = sample_plies(records, site=site, n=8, seed=0)

        assert [r.ply for r in kept] == _expected_plies(site, plies, 8, 0)
        assert all(r in records for r in kept)

    def test_short_games_keep_every_ply(self):
        records = extract_positions(GAME)
        assert sample_plies(records, site="x", n=8, seed=0) == records
        assert sample_plies(records, site="x", n=3, seed=0) == records

    def test_seed_and_site_change_the_choice(self):
        site = "https://lichess.org/sampleAA"
        records = extract_positions(_long_game(site))
        base = [r.ply for r in sample_plies(records, site=site, n=8, seed=0)]
        assert [r.ply for r in sample_plies(records, site=site, n=8, seed=1)] != base
        assert [r.ply for r in sample_plies(records, site=site + "B", n=8, seed=0)] != base
        assert [r.ply for r in sample_plies(records, site=site, n=8, seed=0)] == base


class TestBuildSampling:
    def test_build_samples_per_game_by_site_hash(self, tmp_path):
        site = "https://lichess.org/sampleAA"
        source = _write(tmp_path, "g.pgn.zst", [_long_game(site), GAME])
        out = tmp_path / "positions.parquet"

        stats = build(source, None, out, flush_every=2, positions_per_game=8, sample_seed=3)
        frame = pl.read_parquet(out)

        long_rows = frame.filter(pl.col("game_id") == 1)["ply"].to_list()
        all_plies = [r.ply for r in extract_positions(_long_game(site))]
        assert long_rows == _expected_plies(site, all_plies, 8, 3)
        # The three-ply game keeps all three.
        assert frame.filter(pl.col("game_id") == 2)["ply"].to_list() == [1, 2, 3]
        assert stats["positions"] == 11

    def test_sampling_is_off_by_default(self, tmp_path):
        site = "https://lichess.org/sampleAA"
        source = _write(tmp_path, "g.pgn.zst", [_long_game(site)])
        out = tmp_path / "positions.parquet"
        build(source, 1000, out, flush_every=100)
        assert pl.read_parquet(out).height == 39


class TestBuildLimitsAndSkips:
    def test_limit_games_stops_after_that_many_eligible_games(self, tmp_path):
        games = [GAME.replace("dataset-a", f"g{i}") for i in range(5)]
        source = _write(tmp_path, "g.pgn.zst", games)
        stats = build(source, None, tmp_path / "p.parquet", flush_every=2, limit_games=2)
        assert stats["games_used"] == 2
        assert stats["games_seen"] == 2

    def test_skip_counts_by_reason(self, tmp_path):
        stats = build(
            _write(tmp_path, "g.pgn.zst", [UNANALYSED, ABANDONED, BOT, GAME]),
            None,
            tmp_path / "p.parquet",
            flush_every=2,
        )
        assert stats["skips"] == {"no_eval": 1, "termination": 1, "bot": 1}
        assert stats["skipped_terminations"] == {"Abandoned": 1}

    def test_low_free_disk_aborts(self, tmp_path):
        with pytest.raises(ResourceLimitExceeded, match="disk"):
            build(
                _archive(tmp_path),
                None,
                tmp_path / "p.parquet",
                flush_every=2,
                min_free_disk_bytes=10**18,
            )

    def test_memory_above_limit_aborts(self, tmp_path):
        with pytest.raises(ResourceLimitExceeded, match="memory"):
            build(_archive(tmp_path), None, tmp_path / "p.parquet", flush_every=2, max_rss_bytes=1)


class TestFastPathCheck:
    def test_agreeing_paths_report_no_mismatch(self, tmp_path):
        stats = build(
            _archive(tmp_path),
            None,
            tmp_path / "p.parquet",
            flush_every=2,
            include_fen=True,
            check_fast_path=True,
        )
        assert stats["fast_path"] == {"games_checked": 1, "mismatches": {}, "examples": []}

    def test_variations_use_the_mainline_in_both_modes(self):
        variation = GAME.replace("1... d5 {", "( 1. e4 { [%eval 9.99] [%clk 0:01:00] } ) 1... d5 {")
        assert extract_positions(variation) == extract_positions(GAME)

    def test_a_disagreement_is_counted_with_its_site(self, tmp_path, monkeypatch):
        # Force a disagreement without relying on the extractor losing a real move.
        def dropped_turn(text, *, include_fen=False):
            rows = extract_positions(text, include_fen=include_fen)
            return rows if include_fen else rows[1:]

        monkeypatch.setattr("extract_dataset.extract_positions", dropped_turn)
        stats = build(
            _write(tmp_path, "g.pgn.zst", [GAME]),
            None,
            tmp_path / "p.parquet",
            flush_every=2,
            include_fen=True,
            check_fast_path=True,
        )
        assert stats["fast_path"]["mismatches"] == {"rows_differ": 1}
        assert stats["fast_path"]["examples"] == ["https://lichess.org/dataset-a"]

    def test_check_needs_the_replay(self, tmp_path):
        with pytest.raises(ValueError, match="include_fen"):
            build(_archive(tmp_path), None, tmp_path / "p.parquet", 2, check_fast_path=True)


class TestPerMonth:
    def test_month_offset_formula(self):
        # (years since 2000 * 12 + month) * stride; 2025-11 is month 311.
        assert MONTH_GAME_ID_STRIDE == 1_000_000
        assert month_game_id_offset("2025-11") == 311 * 1_000_000
        assert month_game_id_offset("2026-10") == 322 * 1_000_000

    def test_one_file_per_month_with_disjoint_game_ids(self, tmp_path):
        _write(tmp_path, "2025-11.pgn.zst", [GAME, GAME.replace("dataset-a", "b")])
        _write(tmp_path, "2025-12.pgn.zst", [UNANALYSED, GAME.replace("dataset-a", "c")])
        out_dir = tmp_path / "out"

        results = build_months(
            ["2025-11", "2025-12"],
            source_template=str(tmp_path / "{month}.pgn.zst"),
            out_dir=out_dir,
            out_name="positions_v3_{month}.parquet",
            flush_every=2,
            limit_games=None,
        )

        nov = pl.read_parquet(out_dir / "positions_v3_2025-11.parquet")
        dec = pl.read_parquet(out_dir / "positions_v3_2025-12.parquet")
        assert sorted(set(nov["game_id"].to_list())) == [311_000_001, 311_000_002]
        assert sorted(set(dec["game_id"].to_list())) == [312_000_001]
        assert [r["month"] for r in results] == ["2025-11", "2025-12"]

        sidecar = json.loads((out_dir / "positions_v3_2025-12.extract.json").read_text())
        assert sidecar["month"] == "2025-12"
        assert sidecar["skips"] == {"no_eval": 1}
        assert sidecar["games_used"] == 1


# --- Plan 001 step 3: windowed reads ------------------------------------------------


def _pzstd_archive(tmp_path: Path, games: list[str], chunk: int) -> str:
    """Write `games` in pzstd layout, cutting frames every `chunk` bytes of text."""
    import struct

    from swindlefish.data.windows import SKIPPABLE_MAGIC

    text = "\n\n".join(games).encode()
    compressor = zstd.ZstdCompressor(write_content_size=False)
    out = bytearray()
    for start in range(0, len(text), chunk):
        frame = compressor.compress(text[start : start + chunk])
        out += struct.pack("<III", SKIPPABLE_MAGIC, 4, len(frame)) + frame
    archive = tmp_path / "windowed.pgn.zst"
    archive.write_bytes(bytes(out))
    return str(archive)


class TestWindowedBuild:
    def test_each_window_stops_at_its_share_of_the_cap(self, tmp_path):
        games = [GAME.replace("dataset-a", f"w{i:04d}") for i in range(300)]
        source = _pzstd_archive(tmp_path, games, chunk=3000)
        out = tmp_path / "p.parquet"

        stats = build(source, None, out, flush_every=5, limit_games=6, windows=4)
        frame = pl.read_parquet(out)

        assert stats["games_used"] == 6
        assert [w["cap"] for w in stats["windows"]] == [2, 2, 1, 1]
        assert [w["games_used"] for w in stats["windows"]] == [2, 2, 1, 1]
        assert [w["index"] for w in stats["windows"]] == [0, 1, 2, 3]
        assert all(w["frames"] == 2 and not w["short"] for w in stats["windows"])
        assert sorted(set(frame["game_id"].to_list())) == [1, 2, 3, 4, 5, 6]
        assert frame.height == 6 * 3

    def test_windows_sample_across_the_file_not_its_start(self, tmp_path):
        games = [GAME.replace("dataset-a", f"w{i:04d}") for i in range(300)]
        source = _pzstd_archive(tmp_path, games, chunk=3000)
        out = tmp_path / "p.parquet"

        stats = build(source, None, out, flush_every=5, limit_games=4, windows=4)
        offsets = [w["header_offset"] for w in stats["windows"]]
        size = Path(source).stat().st_size
        assert offsets == sorted(offsets)
        assert offsets[0] < size / 4 < offsets[1] < size / 2 < offsets[2] < 3 * size / 4
        assert offsets[3] > 3 * size / 4

    def test_a_window_short_of_eligible_games_records_the_shortfall(self, tmp_path):
        games = [UNANALYSED.replace("dataset-u", f"u{i:04d}") for i in range(300)]
        games[150] = GAME.replace("dataset-a", "only")
        source = _pzstd_archive(tmp_path, games, chunk=3000)

        stats = build(source, None, tmp_path / "p.parquet", 5, limit_games=8, windows=2)

        assert stats["games_used"] <= 1
        assert sum(w["games_used"] for w in stats["windows"]) == stats["games_used"]
        assert all(w["games_seen"] == w["games_decoded"] for w in stats["windows"])
        assert (
            stats["skips"]["no_eval"]
            == sum(w["games_seen"] for w in stats["windows"]) - (stats["games_used"])
        )

    def test_windows_pass_through_build_months(self, tmp_path):
        games = [GAME.replace("dataset-a", f"w{i:04d}") for i in range(300)]
        archive = Path(_pzstd_archive(tmp_path, games, chunk=3000))
        archive.rename(tmp_path / "2025-11.pgn.zst")

        results = build_months(
            ["2025-11"],
            source_template=str(tmp_path / "{month}.pgn.zst"),
            out_dir=tmp_path / "out",
            flush_every=5,
            limit_games=4,
            windows=2,
        )
        assert results[0]["games_used"] == 4
        assert len(results[0]["windows"]) == 2
        assert min(pl.read_parquet(results[0]["out"])["game_id"]) == 311_000_001


class TestWindowPhase:
    def test_phase_moves_the_windows_and_reads_different_games(self, tmp_path):
        games = [GAME.replace("dataset-a", f"w{i:04d}") for i in range(300)]
        source = _pzstd_archive(tmp_path, games, chunk=3000)
        mid = build(source, None, tmp_path / "a.parquet", 5, limit_games=4, windows=4)
        early = build(
            source, None, tmp_path / "b.parquet", 5, limit_games=4, windows=4, window_phase=0.25
        )
        assert [w["offset"] for w in early["windows"]] < [w["offset"] for w in mid["windows"]]
        size = Path(source).stat().st_size
        assert early["windows"][0]["offset"] == int(0.25 * size / 4)
