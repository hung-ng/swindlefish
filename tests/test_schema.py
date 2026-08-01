import pytest

from swindlefish.data.schema import MATE_CP, PositionRecord


def _record(**overrides):
    base = dict(
        eval_cp=50,
        mate_in=None,
        stm_rating=1200,
        opp_rating=1250,
        stm_clock=60.0,
        opp_clock=45.0,
        ply=30,
        time_control="300+0",
        result=1.0,
    )
    return PositionRecord(**{**base, **overrides})


def test_accepts_eval_position():
    assert _record().eval_scalar == 50


def test_accepts_mate_position():
    r = _record(eval_cp=None, mate_in=3)
    assert r.eval_scalar == MATE_CP


def test_being_mated_is_negative():
    r = _record(eval_cp=None, mate_in=-2)
    assert r.eval_scalar == -MATE_CP


def test_rejects_both_eval_and_mate():
    with pytest.raises(ValueError, match="exactly one"):
        _record(eval_cp=50, mate_in=3)


def test_rejects_neither_eval_nor_mate():
    with pytest.raises(ValueError, match="exactly one"):
        _record(eval_cp=None, mate_in=None)


def test_rejects_nonsense_result():
    with pytest.raises(ValueError, match="result must be"):
        _record(result=0.75)
