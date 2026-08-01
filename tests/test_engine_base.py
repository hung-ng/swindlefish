"""Tests for the shared UCI engine lifecycle."""

from __future__ import annotations

import sys

import pytest

from swindlefish.engines.base import EnginePool, UCIEngine

FAKE_ENGINE = """
import sys
for line in sys.stdin:
    line = line.strip()
    if line == "uci":
        print("id name fake"); print("uciok")
    elif line == "isready":
        print("readyok")
    elif line.startswith("setoption"):
        print("option-ack " + line)
    elif line == "quit":
        break
    sys.stdout.flush()
"""


@pytest.fixture
def fake_engine_path(tmp_path):
    path = tmp_path / "fake_engine.py"
    path.write_text(FAKE_ENGINE)
    return path


def test_handshake_completes(fake_engine_path):
    with UCIEngine([sys.executable, str(fake_engine_path)]) as engine:
        assert engine.is_alive


def test_read_until_returns_lines_through_token(fake_engine_path):
    with UCIEngine([sys.executable, str(fake_engine_path)]) as engine:
        engine.send("isready")
        lines = engine.read_until("readyok")
        assert lines[-1] == "readyok"


def test_set_option_is_sent(fake_engine_path):
    with UCIEngine([sys.executable, str(fake_engine_path)]) as engine:
        engine.set_option("MultiPV", "5")
        engine.send("isready")
        lines = engine.read_until("readyok")
        assert any("option-ack" in line for line in lines)


def test_options_applied_at_construction(fake_engine_path):
    with UCIEngine(
        [sys.executable, str(fake_engine_path)], options={"MultiPV": "3"}
    ) as engine:
        assert engine.is_alive


def test_close_is_idempotent(fake_engine_path):
    engine = UCIEngine([sys.executable, str(fake_engine_path)])
    engine.close()
    engine.close()
    assert not engine.is_alive


def test_restart_respawns_and_handshakes(fake_engine_path):
    with UCIEngine([sys.executable, str(fake_engine_path)]) as engine:
        engine.close()
        engine.restart()
        assert engine.is_alive


def test_read_until_times_out(fake_engine_path):
    with UCIEngine([sys.executable, str(fake_engine_path)], timeout=0.1) as engine:
        engine.send("isready")
        engine.read_until("readyok")
        with pytest.raises(TimeoutError):
            engine.read_until("never-appears")


class TestEnginePool:
    def test_reuses_engine_for_same_key(self, fake_engine_path):
        with EnginePool(lambda _key: UCIEngine([sys.executable, str(fake_engine_path)])) as pool:
            assert pool.get("a") is pool.get("a")

    def test_distinct_keys_get_distinct_engines(self, fake_engine_path):
        with EnginePool(lambda _key: UCIEngine([sys.executable, str(fake_engine_path)])) as pool:
            assert pool.get("a") is not pool.get("b")

    def test_replaces_a_dead_engine(self, fake_engine_path):
        with EnginePool(lambda _key: UCIEngine([sys.executable, str(fake_engine_path)])) as pool:
            first = pool.get("a")
            first.close()
            assert pool.get("a") is not first

    def test_close_shuts_down_all(self, fake_engine_path):
        pool = EnginePool(lambda _key: UCIEngine([sys.executable, str(fake_engine_path)]))
        engine = pool.get("a")
        pool.close()
        assert not engine.is_alive
