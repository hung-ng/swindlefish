from __future__ import annotations

from web.api.services.baselines import compute_baselines


def _baselines(**overrides):
    kwargs = dict(
        stm_clock=30.0,
        opp_clock=10.0,
        stm_rating=1500,
        opp_rating=1500,
        ply=40,
        base_seconds=300.0,
        increment=0.0,
        eval_cp=-400,
    )
    kwargs.update(overrides)
    return {item.key: item for item in compute_baselines(**kwargs)}


def test_values_and_measured_auc_are_exposed() -> None:
    baselines = _baselines(stm_rating=1600, opp_rating=1450)
    assert baselines["clock_advantage"].value == 20.0
    assert baselines["rating_advantage"].value == 150.0
    assert baselines["clock_advantage"].scramble_auc == 0.808
    assert baselines["pressure"].value == 0.1


def test_missing_eval_has_an_explicit_reason() -> None:
    result = _baselines(eval_cp=None)["eval_cp"]
    assert result.value is None
    assert result.note is not None
