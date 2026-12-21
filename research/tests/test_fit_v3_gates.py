"""Tests for the Plan 001 gate script: the parts with a right answer."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import fit_v3_gates as gates  # noqa: E402

from swindlefish.winprob.fit import log_loss  # noqa: E402

SHIPPED = np.array(
    [0.10026, 0.09414, 0.12744, 0.10534, -0.05192, 5.80699, 5.48925, -0.30196, 0.02478,
     -4.72888, 0.47717, 1.57182, -2.04002, 0.02237]
)  # fmt: skip


class TestRowLosses:
    def test_mean_matches_log_loss_including_draws(self):
        y = np.array([1.0, 0.0, 0.5, 1.0])
        p = np.array([0.8, 0.3, 0.5, 0.6])
        assert gates.row_losses(y, p).mean() == pytest.approx(log_loss(y, p))


class TestClusterBootstrap:
    def test_point_estimate_is_the_row_weighted_mean_difference(self):
        game_id = np.array([1, 1, 1, 2, 3, 3])
        new = np.array([0.5, 0.5, 0.5, 0.2, 0.4, 0.4])
        base = np.array([0.6, 0.6, 0.6, 0.2, 0.4, 0.5])
        point, low, high = gates.cluster_bootstrap_delta(game_id, new, base, resamples=200)
        assert point == pytest.approx((new - base).mean())
        assert low <= point <= high

    def test_identical_losses_give_a_zero_width_interval(self):
        game_id = np.repeat(np.arange(50), 4)
        loss = np.linspace(0.1, 0.9, 200)
        assert gates.cluster_bootstrap_delta(game_id, loss, loss, resamples=100) == (0.0, 0.0, 0.0)

    def test_a_uniform_improvement_has_an_interval_below_zero(self):
        rng = np.random.default_rng(0)
        game_id = np.repeat(np.arange(400), 5)
        base = rng.uniform(0.3, 0.9, game_id.size)
        _, _, high = gates.cluster_bootstrap_delta(game_id, base - 0.01, base, resamples=200)
        assert high < 0

    def test_resampling_is_by_game_not_by_row(self):
        # One game carries all the improvement. Row resampling would give a narrow
        # interval; game resampling must allow draws without that game.
        game_id = np.array([0] * 50 + list(range(1, 51)))
        base = np.full(100, 0.5)
        new = base.copy()
        new[:50] -= 0.1
        _, low, high = gates.cluster_bootstrap_delta(game_id, new, base, resamples=500)
        assert high == pytest.approx(0.0)
        assert low < -0.05


class TestRegionG4:
    def test_mask_needs_both_increment_and_low_clock(self):
        increment = np.array([0, 2, 2, 5, 1])
        clock = np.array([10.0, 14.9, 15.0, 3.0, 2.0])
        assert gates.g4_mask(increment, clock).tolist() == [False, True, False, True, False]

    def test_residual_is_predicted_minus_actual_in_points(self):
        y = np.array([1.0, 0.0, 1.0, 0.0])
        p = np.array([0.9, 0.3, 0.2, 0.2])
        mask = np.array([True, True, False, False])
        n, residual = gates.region_residual_pp(y, p, mask)
        assert n == 2
        assert residual == pytest.approx((0.6 - 0.5) * 100.0)

    def test_empty_region_reports_nan(self):
        n, residual = gates.region_residual_pp(np.ones(3), np.ones(3), np.zeros(3, dtype=bool))
        assert n == 0 and np.isnan(residual)


class TestMonotone:
    def test_shipped_curve_is_monotone_on_the_v2_grid(self):
        assert gates.is_monotone(SHIPPED, "v2")["pass"]

    def test_a_negative_eval_slope_fails(self):
        flipped = SHIPPED.copy()
        flipped[0] = -1.0
        result = gates.is_monotone(flipped, "v2")
        assert not result["pass"]
        assert result["min_step"] < 0

    def test_v3_check_uses_the_v3_grid(self):
        coefficients = np.concatenate([SHIPPED, [0.0, 0.0]])
        result = gates.is_monotone(coefficients, "v3")
        assert result["rows"] > gates.is_monotone(SHIPPED, "v2")["rows"]
        assert result["pass"]


class TestSealedMonth:
    def test_loading_the_off_corpus_month_is_refused(self, tmp_path):
        with pytest.raises(ValueError, match="sealed"):
            gates.load_months(tmp_path, ("2026-10", gates.OFF_CORPUS_MONTH))

    def test_training_months_stop_before_the_off_corpus_month(self):
        assert gates.OFF_CORPUS_MONTH not in gates.TRAINING_MONTHS
        assert len(gates.TRAINING_MONTHS) == 12
        assert gates.TRAINING_MONTHS[0] == "2025-11"
        assert gates.TRAINING_MONTHS[-1] == "2026-10"


class TestMonthIndex:
    def test_matches_the_extractor_game_id_blocks(self):
        assert gates._month_index("2025-11") == 311
        assert gates._month_index("2026-10") == 322


class TestV31Selection:
    def test_lower_loss_wins(self):
        assert gates.choose_candidate({"v3_flag": 0.5761, "v3_flag_inc": 0.5759}) == "v3_flag_inc"
        assert gates.choose_candidate({"v3_flag": 0.5758, "v3_flag_inc": 0.5759}) == "v3_flag"

    def test_ties_go_to_c1(self):
        assert gates.choose_candidate({"v3_flag": 0.5760, "v3_flag_inc": 0.5760}) == "v3_flag"

    def test_fresh_files_are_refused_for_the_sealed_month(self, tmp_path):
        with pytest.raises(ValueError, match="sealed"):
            gates.load_months(tmp_path, (gates.OFF_CORPUS_MONTH,), prefix=gates.FRESH_PREFIX)


class TestG9Disagreement:
    def test_region_is_rows_at_least_ten_points_apart(self):
        fitted = np.array([0.50, 0.72, 0.30, 0.55])
        reference = np.array([0.50, 0.60, 0.45, 0.50])
        y = np.array([1.0, 1.0, 0.0, 0.5])
        result = gates.disagreement_check(np.arange(4), y, fitted, reference, resamples=50)
        assert result["n_region"] == 2
        assert result["share"] == pytest.approx(0.5)
        mask = np.array([False, True, True, False])
        assert result["fitted_log_loss"] == pytest.approx(log_loss(y[mask], fitted[mask]))
        assert result["reference_log_loss"] == pytest.approx(log_loss(y[mask], reference[mask]))
        assert result["pass"]

    def test_fitted_must_be_strictly_better(self):
        fitted = np.array([0.8, 0.2])
        reference = np.array([0.2, 0.8])
        y = np.array([0.0, 1.0])
        result = gates.disagreement_check(np.arange(2), y, fitted, reference, resamples=50)
        assert not result["pass"]

    def test_an_empty_region_fails(self):
        p = np.array([0.4, 0.6])
        result = gates.disagreement_check(np.arange(2), np.array([0.0, 1.0]), p, p, resamples=50)
        assert result["n_region"] == 0
        assert not result["pass"]


class TestOffCorpusLoad:
    def _write(self, path, schema_version=2):
        import polars as pl

        pl.DataFrame(
            {c: [1] for c in gates.COLUMNS} | {"schema_version": [schema_version]}
        ).write_parquet(path)

    def test_reads_only_the_sealed_month(self, tmp_path):
        self._write(tmp_path / f"positions_v3_{gates.OFF_CORPUS_MONTH}.parquet")
        frame = gates.load_off_corpus(tmp_path)
        assert frame.height == 1
        assert set(frame.columns) == set(gates.COLUMNS)

    def test_checks_the_schema_version(self, tmp_path):
        self._write(tmp_path / f"positions_v3_{gates.OFF_CORPUS_MONTH}.parquet", 1)
        with pytest.raises(ValueError, match="schema_version"):
            gates.load_off_corpus(tmp_path)


class TestReferenceCurves:
    def test_match_the_baseline_classes_row_by_row(self):
        from swindlefish.winprob.baselines import LichessFormula, StockfishWDL

        eval_cp = np.array([-1200, -300, 0, 45, 45, 800])
        refs = gates.reference_predictions(eval_cp)
        assert refs["lichess"] == pytest.approx([LichessFormula().predict(int(c)) for c in eval_cp])
        assert refs["stockfish_wdl"] == pytest.approx(
            [StockfishWDL().predict(int(c)) for c in eval_cp]
        )


class TestV32:
    def test_fits_only_the_pre_change_months(self):
        assert gates.V32_MONTHS == (
            "2025-11", "2025-12", "2026-01", "2026-02", "2026-03",
            "2026-04", "2026-05", "2026-06", "2026-07",
        )  # fmt: skip

    def test_gate_files_are_phase_075(self):
        assert gates.P75_PREFIX == "positions_v3p75_"

    def test_off_corpus_load_takes_a_file_name(self, tmp_path):
        import polars as pl

        pl.DataFrame({c: [1] for c in gates.COLUMNS} | {"schema_version": [2]}).write_parquet(
            tmp_path / "positions_v32dec_2026-12.parquet"
        )
        frame = gates.load_off_corpus(tmp_path, "positions_v32dec_2026-12.parquet")
        assert frame.height == 1


class TestV33Selection:
    def _r(self, ws, ll, mono=True, k=21):
        return {"winning_scramble_pp": ws, "log_loss": ll, "monotone": mono, "n_features": k}

    def test_smallest_absolute_residual_among_eligible(self):
        results = {
            "v3_flag_inc_r": self._r(4.0, 0.5700),
            "v3_flag_inc_m": self._r(-2.0, 0.5700),
            "v3_flag_inc_rm": self._r(3.0, 0.5700, k=22),
        }
        assert gates.choose_v33(results, c2_log_loss=0.5701) == "v3_flag_inc_m"

    def test_ineligible_candidates_are_skipped(self):
        results = {
            "v3_flag_inc_r": self._r(1.0, 0.5700, mono=False),
            "v3_flag_inc_m": self._r(5.5, 0.5700),
            "v3_flag_inc_rm": self._r(0.5, 0.5702, k=22),
        }
        assert gates.choose_v33(results, c2_log_loss=0.5701) is None

    def test_log_loss_equal_to_c2_is_allowed(self):
        assert gates.choose_v33({"v3_flag_inc_r": self._r(4.0, 0.5701)}, c2_log_loss=0.5701) == (
            "v3_flag_inc_r"
        )

    def test_tie_within_005pp_goes_to_fewer_features(self):
        results = {
            "v3_flag_inc_rm": self._r(2.00, 0.5700, k=22),
            "v3_flag_inc_r": self._r(2.04, 0.5700, k=21),
        }
        assert gates.choose_v33(results, c2_log_loss=0.5701) == "v3_flag_inc_r"

    def test_candidates_and_gate_files(self):
        assert gates.V33_CANDIDATES == ("v3_flag_inc_r", "v3_flag_inc_m", "v3_flag_inc_rm")
        assert gates.P875_PREFIX == "positions_v3p875_"


class TestV34:
    def test_gate_files_and_bar(self):
        assert gates.P375_PREFIX == "positions_v3p375_"
        assert gates.G5A_MAX_SHARE == 0.0001

    def test_guard_share_counts_rows_with_a_negative_eval_slope(self):
        import polars as pl

        from swindlefish.winprob.fit import feature_names

        x = pl.DataFrame(
            {
                "eval_cp": [-300.0, 0.0, 300.0, 500.0],
                "stm_rating": [1500] * 4,
                "opp_rating": [1500] * 4,
                "stm_clock": [30] * 4,
                "opp_clock": [30] * 4,
                "is_mate": [False] * 4,
                "base_seconds": [180] * 4,
                "increment": [0] * 4,
            }
        )
        w = np.zeros(len(feature_names("v3_flag_inc_r")))
        w[0] = -0.2
        assert gates.guard_share(x, w, "v3_flag_inc_r") == 1.0
        w[0] = 0.2
        assert gates.guard_share(x, w, "v3_flag_inc_r") == 0.0


@pytest.mark.parametrize(
    "candidate,baseline,expected",
    [(False, False, None), (True, False, "candidate"), (False, True, "baseline")],
)
def test_final_decision_requires_earlier_eligibility(
    tmp_path, monkeypatch, candidate, baseline, expected
):
    import json

    import polars as pl

    model = {"coefficients": [], "intercept": 0}
    fits = tmp_path / "fit.json"
    fits.write_text(
        json.dumps(
            dict(
                candidate=model,
                baseline=model,
                chosen="v2",
                candidate_ships=candidate,
                baseline_eligible=baseline,
            )
        )
    )
    filename = "synthetic.parquet"
    pl.DataFrame(
        {c: [1, 2] for c in gates.COLUMNS}
        | {
            "result": [0, 1],
            "schema_version": [2, 2],
        }
    ).write_parquet(tmp_path / filename)
    monkeypatch.setattr(gates, "predict", lambda *a: np.array([0.1, 0.9]))
    monkeypatch.setattr(
        gates,
        "calibration_block",
        lambda *a: dict(
            log_loss=0.1, deciles=[], regions={}, worst_decile_pp=0, worst_decile_pass=True
        ),
    )
    got = gates.run_offcorpus(tmp_path, fits, filename)
    assert got["file"] == filename
    assert got["ships"] == expected
    if not candidate:
        old = json.loads(fits.read_text())
        old.pop("baseline_eligible")
        fits.write_text(json.dumps(old | {"judge_prefix": gates.FRESH_PREFIX}))
        assert gates.run_offcorpus(tmp_path, fits, filename)["ships"] == "baseline"
    fits.write_text(
        json.dumps(
            {
                "candidate": model,
                "baseline": model,
                "chosen": "v2",
                "judge_prefix": gates.P375_PREFIX,
            }
        )
    )
    with pytest.raises(ValueError, match="December re-score"):
        gates.run_offcorpus(tmp_path, fits)
    with pytest.raises(ValueError, match="Stockfish 16 re-score"):
        gates.run_offcorpus(tmp_path, fits, filename)


def test_december_gate_rejects_a_wrong_month_or_incomplete_sample(tmp_path, monkeypatch):
    import polars as pl
    import rescore_sf16 as sf
    from extract_dataset import month_game_id_offset

    monkeypatch.setattr(sf, "SAMPLE_ROWS", 2)
    path = tmp_path / "gate.parquet"
    ids = month_game_id_offset("2026-12")
    f = pl.DataFrame(
        dict(
            key=["a", "b"],
            fen=["a", "b"],
            game_id=[ids + 1, ids + 2],
            lichess_eval_cp=[10, 11],
            lichess_is_mate=[False, False],
            sf16_sample=["a" * 64] * 2,
            sf16_network=[sf.NETWORK_SHA] * 2,
            sf16_depth=[12, 12],
            sf16_multipv=[20, 20],
        )
    )
    f.write_parquet(path)
    gates.require_december_rescore(path)
    for bad in [
        f.head(1),
        f.with_columns(game_id=month_game_id_offset("2026-11") + 1),
        f.with_columns(sf16_depth=11),
        f.with_columns(key=pl.lit("a")),
    ]:
        bad.write_parquet(path)
        with pytest.raises(ValueError, match="complete December"):
            gates.require_december_rescore(path)
