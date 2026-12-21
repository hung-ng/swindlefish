"""Check the exported model and training helpers without game archives or engines."""

import hashlib
import json
import sys
from pathlib import Path

import chess
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fit_policy_v61 as study
import policy_v61 as policy

from swindlefish.winprob.policy_v61 import WEIGHTS, exchanges


def context(fen=chess.STARTING_FEN):
    b = chess.Board(fen)
    moves = [(m.uci(), 20 - 11 * i) for i, m in enumerate(list(b.legal_moves)[:20])]
    return dict(
        fen=fen,
        moves=moves,
        ply=22,
        stm_clock=83.4,
        opp_clock=101.2,
        stm_rating=1450,
        opp_rating=1820,
        increment=2,
        base_seconds=180,
    )


@pytest.mark.parametrize(
    "fen",
    [
        chess.STARTING_FEN,
        "8/8/8/8/8/2K5/kp6/8 b - - 3 75",
        "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1",
        "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1",
    ],
)
def test_teacher_free_features_use_no_search_scores(fen):
    row = context(fen)
    b = chess.Board(fen)
    a = policy.inputs(row, [0] * 4096)
    ctx = policy.blind_context(b, row, b.legal_moves.count())
    features = [policy.blind_inputs(b, b.parse_uci(move), ctx) for move, _ in row["moves"]]
    np.testing.assert_allclose(a[:, policy.BLIND_COLUMNS], features, atol=1e-6)
    assert b.fen() == fen
    changed = dict(row, played="none", target=[1000, 200], maia=[0.0], deeper=[100, -200])
    np.testing.assert_array_equal(a, policy.inputs(changed, [0] * 4096))


def test_prior_is_color_relative_but_keeps_files_distinct():
    assert policy.prior_key("e2e4", True) == policy.prior_key("e7e5", False)
    assert policy.prior_key("e2e4", True) != policy.prior_key("d7d5", False)


def test_masked_softmax_gradient_matches_finite_difference():
    rng = np.random.default_rng(9)
    x = rng.normal(size=(2, 3, 4))
    params = [rng.normal(size=s) for s in [(4, 2), (2,), (2,)]]
    y = np.array([[0.1, 0.2, 0.7], [0.4, 0.35, 0.0]])
    valid = y > 0

    def loss():
        w, b, v = params
        probs = policy.normalize(np.tanh(x @ w + b) @ v, valid)
        assert probs[1, -1] == 0
        return -np.sum(y[valid] * np.log(probs[valid])) / 2

    for param, grad in zip(params, policy.gradients(x, y, valid, *params), strict=True):
        numerical = np.empty_like(param)
        for index in np.ndindex(param.shape):
            z = param[index]
            param[index] = z + 1e-6
            high = loss()
            param[index] = z - 1e-6
            low = loss()
            param[index] = z
            numerical[index] = (high - low) / 2e-6
        np.testing.assert_allclose(grad, numerical, atol=1e-8)


def test_repeated_games_and_games_used_for_training_are_rejected():
    with pytest.raises(ValueError):
        study.check_games([dict(site="a"), dict(site="a")], set())
    with pytest.raises(ValueError):
        study.check_games([dict(site="b")], {"b"})


def test_uncovered_moves_count_as_misses_and_carry_no_human_training_weight():
    y = np.zeros((2, 20, 3))
    y[:, :2, 0] = 1
    y[:, :2, 1] = [0.6, 0.2]
    y[0, 0, 2] = 1
    q = policy.target(y, 1)
    metrics = policy.summarize(q, y)
    assert metrics["top1"] == metrics["top3"] == 0.5
    assert metrics["covered_nll"] == pytest.approx(-np.log(0.75))
    assert policy.target(y, 0)[1].sum() == 0
    assert policy.target(y, 0.75)[1].sum() == pytest.approx(0.75)
    assert policy.summarize(q[1:], y[1:])["covered_nll"] is None
    assert study.paired([], []) == dict(delta=None, ci=None)


def test_each_prediction_uses_only_other_games_for_fitting(monkeypatch):
    x = np.arange(6, dtype=float)[:, None, None] * np.ones((6, 2, 1))
    y = np.ones((6, 2, 3))

    def memorise(a, b):
        return set(a[:, 0, 0])

    def score(seen, a, mask):
        requested = set(a[:, 0, 0])
        assert requested.isdisjoint(seen)
        assert requested | seen == set(range(6))
        return np.full(mask.shape, 0.5)

    monkeypatch.setattr(study, "train_policy", memorise)
    monkeypatch.setattr(study, "predict", score)
    np.testing.assert_allclose(study.cross_fit(x, y, {}, None, "classical"), 0.5)


def test_exported_policy_handles_played_and_unplayed_positions():
    model = policy.load_policy()
    row = context()
    first = policy.move_weights(model, row)
    assert len(first) == 20
    assert (first >= 0).all()
    assert first.sum() == pytest.approx(1)
    changed = dict(row, played="g1f3", target=[-100, 100], deeper=[0, 10])
    np.testing.assert_allclose(first, policy.move_weights(model, changed))
    with pytest.raises(ValueError):
        policy.move_weights(model, dict(row, moves=row["moves"][:-1]))


def test_single_position_matches_batched_predictions_with_padding():
    model = policy.load_policy()
    samples = [context(), context("8/8/8/8/8/2K5/kp6/8 b - - 3 75")]
    for row in samples:
        row.update(maia=[1 / len(row["moves"])] * len(row["moves"]), played=row["moves"][0][0])
    x, y = policy.prepare_rows(samples, model["counts"])
    predictions = policy.predict(model, x, y[:, :, 0] > 0)
    for row, batched in zip(samples, predictions, strict=True):
        n = len(row["moves"])
        np.testing.assert_allclose(policy.move_weights(model, row), batched[:n], atol=1e-6)
        assert not batched[n:].any()


def test_recapture_cost_includes_defender_and_allows_declining_an_exchange():
    hanging = chess.Board("7k/8/4p3/3N4/8/8/8/K7 b - - 0 1")
    defended = chess.Board("7k/8/4p3/3N4/2P5/8/8/K7 b - - 0 1")
    losing = chess.Board("7k/8/3q4/3N4/2P5/8/8/K7 b - - 0 1")
    assert exchanges(hanging, chess.D5) == 3
    assert exchanges(defended, chess.D5) == 2
    assert exchanges(losing, chess.D5) == 0


def test_export_matches_measured_model_and_uses_only_aggregate_counts():
    report = json.loads(
        (Path(__file__).resolve().parents[2] / "docs/v61-policy-results.json").read_text()
    )
    model = json.loads(WEIGHTS.read_text())
    keys = {"mean", "std", "w", "b", "v"}
    assert set(model) == keys | {"counts", "prior"}
    assert set(model["prior"]) == keys
    assert len(model["counts"]) == 4096
    assert sum(model["counts"]) == report["prior"]["positions"]
    digest = hashlib.sha256(WEIGHTS.read_bytes()).hexdigest()
    for k in ("classical", "nnue", "additional_nnue7"):
        assert digest == report[k]["lock"]["policy"]
    chosen = min(report["trials"], key=lambda k: report["trials"][k][0]["covered_nll"])
    assert chosen == report["classical"]["lock"]["selected"]
