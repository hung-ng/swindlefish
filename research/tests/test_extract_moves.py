"""Tests for the move-prediction dataset extractor."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "extract_moves", Path(__file__).parent.parent / "scripts" / "extract_moves.py"
)
assert _SPEC is not None and _SPEC.loader is not None
extract_moves = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(extract_moves)


class TestParseTimeControl:
    def test_returns_base_and_increment(self):
        assert extract_moves._parse_time_control("300+3") == (300.0, 3.0)

    def test_zero_increment(self):
        assert extract_moves._parse_time_control("60+0") == (60.0, 0.0)

    @pytest.mark.parametrize("value", ["", "-", "unlimited", "300", "abc+3", "300+x"])
    def test_unparseable_returns_none(self, value):
        # Rows without a time control cannot yield `pressure()`, so the caller
        # skips them rather than storing a null the fit would have to handle.
        assert extract_moves._parse_time_control(value) is None


class TestClockBucket:
    @pytest.mark.parametrize(
        ("seconds", "expected"),
        [
            (0.0, "<10s"),
            (9.9, "<10s"),
            (10.0, "10-30s"),
            (59.9, "30s-1m"),
            (120.0, "2-5m"),
            (10_000.0, ">5m"),
        ],
    )
    def test_buckets_are_half_open_and_cover_the_range(self, seconds, expected):
        assert extract_moves.clock_bucket(seconds) == expected

    def test_negative_clock_has_no_bucket(self):
        assert extract_moves.clock_bucket(-1.0) is None


class TestSchema:
    def test_carries_the_fields_the_temperature_fit_needs(self):
        # `pressure()` takes clock, base and increment; without the latter two a
        # 20-second clock is unreadable, so the fit cannot use the row.
        for field in ("stm_clock", "base_seconds", "increment", "stm_rating"):
            assert field in extract_moves.SCHEMA
