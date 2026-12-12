"""The Plan 010 opponent factory: construction routing and output routing."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from opponent_choice import (  # noqa: E402
    UNTRUNCATED_TOP_K,
    build_opponent,
    engine_identities,
    routed_output,
)

from swindlefish.opponent import MaiaOpponent, StockfishNoise, TemptedNoise  # noqa: E402


class _FakeEngine:
    identity = "Stockfish 19"


class _FakePool:
    identity = "Lc0 v0.32.1+git.dirty"

    def close(self) -> None:
        pass


def test_builds_each_named_model():
    params = {"base_cp": 20.0, "rating_slope": 0.00025, "scramble_gain": 2.5}
    engine = _FakeEngine()
    assert isinstance(build_opponent("stockfish-noise", engine, params), StockfishNoise)
    assert isinstance(build_opponent("tempted-noise", engine, params), TemptedNoise)
    # MaiaPool is lazy: constructing MaiaOpponent loads no weights.
    assert isinstance(build_opponent("maia", engine, params), MaiaOpponent)


def test_unknown_name_raises():
    with pytest.raises(ValueError, match="unknown opponent model"):
        build_opponent("gpt", _FakeEngine(), {})


def test_output_routing_preserves_default_and_suffixes_others():
    assert routed_output("data/x.json", "stockfish-noise") == "data/x.json"
    assert routed_output("data/x.json", "maia") == "data/x_maia.json"
    assert routed_output("data/x.json", "tempted-noise") == "data/x_tempted_noise.json"


def test_untruncated_top_k_exceeds_any_legal_move_count():
    """Phase 1 reads the untruncated policy, expressed as an unreachable `top_k`.

    218 is the maximum number of legal moves in any chess position, so a `top_k`
    above it truncates nothing for any model.
    """
    assert UNTRUNCATED_TOP_K > 218


class TestEngineIdentities:
    """Each output records the binaries that produced it, as they reported themselves."""

    def test_stockfish_models_record_stockfish_only(self):
        params = {"base_cp": 20.0, "rating_slope": 0.00025, "scramble_gain": 2.5}
        engine = _FakeEngine()
        opponent = build_opponent("stockfish-noise", engine, params)

        assert engine_identities(engine, opponent) == {"stockfish": "Stockfish 19"}

    def test_maia_records_the_lc0_version_too(self):
        opponent = MaiaOpponent(pool=_FakePool())

        assert engine_identities(_FakeEngine(), opponent) == {
            "stockfish": "Stockfish 19",
            "lc0": "Lc0 v0.32.1+git.dirty",
        }
