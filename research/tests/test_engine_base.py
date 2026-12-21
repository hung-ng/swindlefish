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


def test_timed_out_handshake_closes_the_process(tmp_path):
    marker = tmp_path / "stopped"
    script = FAKE_ENGINE.replace('print("uciok")', "pass").replace(
        "break", "open(sys.argv[1], 'w').close(); break"
    )
    with pytest.raises(TimeoutError):
        UCIEngine([sys.executable, "-c", script, str(marker)], timeout=0.25)
    assert marker.exists()


def test_handshake_completes(fake_engine_path):
    with UCIEngine([sys.executable, str(fake_engine_path)]) as engine:
        assert engine.is_alive


def test_handshake_records_the_reported_engine_identity(fake_engine_path):
    with UCIEngine([sys.executable, str(fake_engine_path)]) as engine:
        assert engine.identity == "fake"


def test_missing_engine_identity_closes_the_spawned_process(tmp_path):
    marker = tmp_path / "quit-received"
    path = tmp_path / "anonymous_engine.py"
    path.write_text(
        """
import pathlib, sys
marker = pathlib.Path(sys.argv[1])
for line in sys.stdin:
    if line.strip() == "uci":
        print("uciok", flush=True)
    elif line.strip() == "quit":
        marker.write_text("yes")
        break
"""
    )

    with pytest.raises(RuntimeError, match="did not report a UCI identity"):
        UCIEngine([sys.executable, str(path), str(marker)])

    assert marker.read_text() == "yes"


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
    with UCIEngine([sys.executable, str(fake_engine_path)], options={"MultiPV": "3"}) as engine:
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


# An engine that answers the handshake, then chatters `info` lines forever without
# ever producing the token. This is the shape that wedged four full scans: the
# per-line `timeout` never fires because output keeps arriving, so only a wall-clock
# deadline can end the call.
CHATTERING_ENGINE = """
import sys, time, threading

def chatter():
    while True:
        sys.stdout.write("info depth 1 score cp 0\\n")
        sys.stdout.flush()
        time.sleep(0.01)

for line in sys.stdin:
    line = line.strip()
    if line == "uci":
        sys.stdout.write("id name chatty\\nuciok\\n")
    elif line == "isready":
        sys.stdout.write("readyok\\n")
    elif line.startswith("go"):
        threading.Thread(target=chatter, daemon=True).start()
    elif line == "quit":
        break
    sys.stdout.flush()
"""


@pytest.fixture
def chattering_engine_path(tmp_path):
    path = tmp_path / "chatty_engine.py"
    path.write_text(CHATTERING_ENGINE)
    return path


def test_deadline_fires_while_output_keeps_arriving(chattering_engine_path):
    """The bug this guards: `timeout` restarts on every line, so it never trips."""
    with UCIEngine(
        [sys.executable, str(chattering_engine_path)], timeout=5.0, deadline=1.0
    ) as engine:
        engine.send("go")
        with pytest.raises(TimeoutError, match="did not produce"):
            engine.read_until("bestmove")


def test_deadline_does_not_fire_on_normal_reads(fake_engine_path):
    with UCIEngine([sys.executable, str(fake_engine_path)], deadline=10.0) as engine:
        engine.send("isready")
        assert engine.read_until("readyok")[-1] == "readyok"
