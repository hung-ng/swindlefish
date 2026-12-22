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
        print("id name fake")
        print("uciok")
    elif line == "isready":
        print("readyok")
    elif line.startswith("setoption"):
        print("option-ack " + line)
    elif line == "quit":
        break
    sys.stdout.flush()
"""


FAKE_COMMAND = [sys.executable, "-c", FAKE_ENGINE]


@pytest.mark.parametrize(
    "response, error, message",
    [
        ("id name fake", TimeoutError, "uciok"),
        ("uciok", RuntimeError, "did not report a UCI identity"),
    ],
    ids=["timeout", "missing-identity"],
)
def test_failed_handshake_closes_the_process(tmp_path, response, error, message):
    marker = tmp_path / "quit-received"
    script = """
import pathlib, sys
for line in sys.stdin:
    if line.strip() == "uci":
        print(sys.argv[1], flush=True)
    elif line.strip() == "quit":
        pathlib.Path(sys.argv[2]).write_text("yes")
        break
"""
    with pytest.raises(error, match=message):
        UCIEngine([sys.executable, "-c", script, response, str(marker)], timeout=0.25)
    assert marker.read_text() == "yes"


def test_handshake_starts_the_engine_and_records_its_identity():
    with UCIEngine(FAKE_COMMAND) as engine:
        assert engine.is_alive
        assert engine.identity == "fake"


def test_read_until_includes_the_option_acknowledgment_and_ready_token():
    with UCIEngine(FAKE_COMMAND) as engine:
        engine.set_option("MultiPV", "5")
        engine.send("isready")
        assert engine.read_until("readyok") == [
            "option-ack setoption name MultiPV value 5",
            "readyok",
        ]


def test_options_applied_at_construction():
    with UCIEngine(FAKE_COMMAND, options={"MultiPV": "3"}) as engine:
        assert engine.is_alive


def test_close_is_idempotent():
    engine = UCIEngine(FAKE_COMMAND)
    engine.close()
    engine.close()
    assert not engine.is_alive


def test_restart_respawns_and_handshakes():
    with UCIEngine(FAKE_COMMAND) as engine:
        engine.close()
        engine.restart()
        assert engine.is_alive


def test_read_until_times_out():
    with UCIEngine(FAKE_COMMAND, timeout=0.1) as engine:
        engine.send("isready")
        engine.read_until("readyok")
        with pytest.raises(TimeoutError):
            engine.read_until("never-appears")


def test_pool_reuses_one_engine_per_key_and_closes_them_all():
    with EnginePool(lambda _key: UCIEngine(FAKE_COMMAND)) as pool:
        first = pool.get("a")
        second = pool.get("b")
        assert first is pool.get("a")
        assert first is not second
        assert first.is_alive and second.is_alive
    assert not first.is_alive
    assert not second.is_alive


def test_pool_replaces_a_dead_engine():
    with EnginePool(lambda _key: UCIEngine(FAKE_COMMAND)) as pool:
        first = pool.get("a")
        first.close()
        assert pool.get("a") is not first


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


def test_deadline_fires_while_output_keeps_arriving():
    command = [sys.executable, "-c", CHATTERING_ENGINE]
    with UCIEngine(command, timeout=5.0, deadline=1.0) as engine:
        engine.send("go")
        with pytest.raises(TimeoutError, match="did not produce"):
            engine.read_until("bestmove")


def test_deadline_does_not_fire_on_normal_reads():
    with UCIEngine(FAKE_COMMAND, deadline=10.0) as engine:
        engine.send("isready")
        assert engine.read_until("readyok")[-1] == "readyok"
