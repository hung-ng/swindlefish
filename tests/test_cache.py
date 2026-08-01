"""Tests for the persistent engine-result cache."""

from __future__ import annotations

from swindlefish.cache import EvalCache, canonical_params

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


def test_miss_then_hit(tmp_path):
    with EvalCache(tmp_path / "c.sqlite") as cache:
        assert cache.get(START_FEN, "stockfish-18", "d12") is None
        cache.put(START_FEN, "stockfish-18", "d12", b"payload")
        assert cache.get(START_FEN, "stockfish-18", "d12") == b"payload"


def test_counts_hits_and_misses(tmp_path):
    with EvalCache(tmp_path / "c.sqlite") as cache:
        cache.get(START_FEN, "e", "p")
        cache.put(START_FEN, "e", "p", b"x")
        cache.get(START_FEN, "e", "p")
        assert (cache.misses, cache.hits) == (1, 1)


def test_params_distinguish_entries(tmp_path):
    with EvalCache(tmp_path / "c.sqlite") as cache:
        cache.put(START_FEN, "stockfish-18", "d12", b"shallow")
        assert cache.get(START_FEN, "stockfish-18", "d16") is None


def test_engine_distinguishes_entries(tmp_path):
    with EvalCache(tmp_path / "c.sqlite") as cache:
        cache.put(START_FEN, "stockfish-18", "d12", b"sf")
        assert cache.get(START_FEN, "maia-1500", "d12") is None


def test_put_replaces_an_existing_value(tmp_path):
    with EvalCache(tmp_path / "c.sqlite") as cache:
        cache.put(START_FEN, "e", "p", b"first")
        cache.put(START_FEN, "e", "p", b"second")
        assert cache.get(START_FEN, "e", "p") == b"second"


def test_persists_across_instances(tmp_path):
    path = tmp_path / "c.sqlite"
    with EvalCache(path) as cache:
        cache.put(START_FEN, "e", "p", b"kept")
    with EvalCache(path) as cache:
        assert cache.get(START_FEN, "e", "p") == b"kept"


def test_creates_parent_directory(tmp_path):
    with EvalCache(tmp_path / "nested" / "dir" / "c.sqlite") as cache:
        cache.put(START_FEN, "e", "p", b"x")
        assert cache.get(START_FEN, "e", "p") == b"x"


class TestCanonicalParams:
    def test_order_independent(self):
        assert canonical_params(depth=12, multipv=5) == canonical_params(multipv=5, depth=12)

    def test_values_change_the_key(self):
        assert canonical_params(depth=12) != canonical_params(depth=16)

    def test_types_change_the_key(self):
        assert canonical_params(depth=12) != canonical_params(depth="12")
