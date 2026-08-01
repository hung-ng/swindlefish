import pytest

from swindlefish.winprob.baselines import LichessFormula, StockfishWDL
from swindlefish.winprob.model import WinProbModel


def test_satisfies_protocol():
    assert isinstance(LichessFormula(), WinProbModel)


def test_equal_position_is_even():
    assert LichessFormula().predict(0) == 0.5


def test_symmetric_about_zero():
    m = LichessFormula()
    assert m.predict(300) + m.predict(-300) == 1.0


def test_monotonic_in_eval():
    m = LichessFormula()
    scores = [m.predict(cp) for cp in range(-800, 801, 100)]
    assert scores == sorted(scores)


def test_saturates_when_winning():
    # The flat tail of the S-curve is what makes swindles cheap: out at the
    # extremes, large eval changes barely move win probability.
    m = LichessFormula()
    assert m.predict(2000) > 0.99


def test_ignores_rating_and_clock():
    # Documents the limitation the fitted curve exists to remove.
    m = LichessFormula()
    a = m.predict(-400, stm_rating=1000, stm_clock=5.0)
    b = m.predict(-400, stm_rating=2400, stm_clock=600.0)
    assert a == b


class TestStockfishWDL:
    def test_satisfies_protocol(self):
        assert isinstance(StockfishWDL(), WinProbModel)

    def test_equal_position_is_even(self):
        assert StockfishWDL().predict(0) == pytest.approx(0.5)

    def test_symmetric_about_zero(self):
        m = StockfishWDL()
        assert m.predict(300) + m.predict(-300) == pytest.approx(1.0)

    def test_monotonic_in_eval(self):
        m = StockfishWDL()
        scores = [m.predict(cp) for cp in range(-2000, 2001, 50)]
        assert scores == sorted(scores)

    def test_steeper_than_lichess_in_the_tails(self):
        # The entire premise of plan 001: the engine's self-play curve is far more
        # confident in a lost position than humans actually are. If this inverts,
        # the coefficients are wrong.
        sf, lichess = StockfishWDL(), LichessFormula()
        assert sf.predict(-800) < lichess.predict(-800)
        assert sf.predict(800) > lichess.predict(800)

    def test_near_zero_when_clearly_lost(self):
        # The "~0%" that Phase 2's pass condition was stated against.
        assert StockfishWDL().predict(-800) < 0.01

    def test_clamps_extreme_evals(self):
        # Mate scores arrive as +/-10000cp; the model must not overflow on them.
        m = StockfishWDL()
        assert 0.0 <= m.predict(-10_000) <= 1.0
        assert 0.0 <= m.predict(10_000) <= 1.0
