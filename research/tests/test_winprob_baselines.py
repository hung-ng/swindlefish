import pytest

from swindlefish.winprob.baselines import LichessFormula, StockfishWDL
from swindlefish.winprob.model import WinProbModel


@pytest.mark.parametrize("model", [LichessFormula(), StockfishWDL()], ids=lambda model: model.name)
class TestBaseline:
    def test_symmetric_about_an_even_position(self, model):
        assert isinstance(model, WinProbModel)
        assert model.predict(0) == 0.5
        assert model.predict(300) + model.predict(-300) == 1.0

    def test_monotone_and_bounded_through_mate_scores(self, model):
        evaluations = [-10_000, *range(-2000, 2001, 50), 10_000]
        scores = [model.predict(cp) for cp in evaluations]
        assert scores == sorted(scores)
        assert 0.0 <= scores[0] <= scores[-1] <= 1.0

    def test_ignores_rating_and_clock(self, model):
        fast = model.predict(-400, stm_rating=1000, stm_clock=5.0)
        slow = model.predict(-400, stm_rating=2400, stm_clock=600.0)
        assert fast == slow


def test_stockfish_is_more_confident_in_decisive_positions():
    sf, lichess = StockfishWDL(), LichessFormula()
    assert sf.predict(-800) < lichess.predict(-800)
    assert sf.predict(800) > lichess.predict(800)
    assert sf.predict(-800) < 0.01
    assert lichess.predict(2000) > 0.99
