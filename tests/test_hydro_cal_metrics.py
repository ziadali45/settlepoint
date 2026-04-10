"""Hand-computed fit metrics and confidence grades.

Every expected number below is worked by hand in the comments,
not copied from the implementation's output.
"""

from __future__ import annotations

import pytest

from settlepoint import hydro_cal_metrics as metrics


def test_series_metrics_hand_computed() -> None:
    # observed 10/20/30/40, modelled 12/18/33/37.
    # errors +2/-2/+3/-3: bias 0, MAE 2.5, SSE 4+4+9+9=26,
    # RMSE sqrt(26/4)=sqrt(6.5)=2.5495, mean observed 25 so
    # RMSE is 10.20% of mean. SST about mean 25:
    # 225+25+25+225=500, NSE=1-26/500=0.948. PBIAS 0 (sums both
    # 100). Peak 37 vs 40 is -7.5%. Within 10%: 18, 33, 37 yes,
    # 12 vs 10 no, so 75%.
    result = metrics.series_metrics([10.0, 20.0, 30.0, 40.0], [12.0, 18.0, 33.0, 37.0])
    assert result["points"] == 4
    assert result["mean_observed"] == 25.0
    assert result["mean_modelled"] == 25.0
    assert result["bias"] == 0.0
    assert result["pbias_pct"] == 0.0
    assert result["mae"] == 2.5
    assert result["rmse"] == 2.5495
    assert result["rmse_pct_of_mean"] == 10.2
    assert result["nse"] == 0.948
    assert result["peak_observed"] == 40.0
    assert result["peak_modelled"] == 37.0
    assert result["peak_error_pct"] == -7.5
    assert result["volume_ratio"] == 1.0
    assert result["within_10pct_pct"] == 75.0


def test_perfect_series_scores_one() -> None:
    result = metrics.series_metrics([5.0, 15.0, 25.0], [5.0, 15.0, 25.0])
    assert result["nse"] == 1.0
    assert result["r_squared"] == 1.0
    assert result["kge"] == 1.0
    assert result["rmse"] == 0.0
    assert metrics.grade_metrics(result) == {"grade": "A", "confidence": "high", "graded": True}


def test_mean_predictor_scores_zero_nse() -> None:
    # Predicting the observed mean (20) every time: SSE equals
    # SST (100+0+100), so NSE is exactly 0 by construction.
    result = metrics.series_metrics([10.0, 20.0, 30.0], [20.0, 20.0, 20.0])
    assert result["nse"] == 0.0
    assert result["bias"] == 0.0
    assert result["rmse"] == 8.165  # sqrt(200/3)
    assert metrics.grade_metrics(result)["grade"] == "D"


def test_doubling_everything_is_deeply_negative() -> None:
    # errors +10/+20, SSE 500, SST about mean 15 is 25+25=50,
    # NSE = 1-10 = -9; PBIAS = 30/30 = 100%.
    result = metrics.series_metrics([10.0, 20.0], [20.0, 40.0])
    assert result["nse"] == -9.0
    assert result["pbias_pct"] == 100.0
    assert result["volume_ratio"] == 2.0


def test_constant_observed_has_no_nse() -> None:
    result = metrics.series_metrics([10.0, 10.0, 10.0], [10.0, 11.0, 9.0])
    assert result["nse"] is None
    assert result["rmse"] == 0.8165  # sqrt(2/3)
    assert metrics.grade_metrics(result)["grade"] == "ungraded"


def test_empty_and_mismatched_series() -> None:
    empty = metrics.series_metrics([], [])
    assert empty["points"] == 0
    assert empty["nse"] is None
    assert metrics.grade_metrics(empty)["confidence"] == "insufficient_data"
    with pytest.raises(ValueError):
        metrics.series_metrics([1.0], [1.0, 2.0])


def test_grade_bands_are_stated_thresholds() -> None:
    def graded(nse: float, pbias: float, rmse_pct: float) -> str:
        row = {"points": 10, "nse": nse, "pbias_pct": pbias, "rmse_pct_of_mean": rmse_pct}
        return str(metrics.grade_metrics(row)["grade"])

    assert graded(0.75, 10.0, 15.0) == "A"
    assert graded(0.74, 0.0, 5.0) == "B"
    assert graded(0.90, 12.0, 5.0) == "B"  # bias caps the grade
    assert graded(0.60, 20.0, 25.0) == "C"
    assert graded(0.10, 35.0, 45.0) == "D"
    assert graded(-0.20, 5.0, 10.0) == "E"
    assert graded(0.90, 60.0, 5.0) == "E"


def test_evaluate_points_excludes_bad_quality() -> None:
    points = [
        {
            "observed_flow_l_s": 10.0,
            "modelled_flow_l_s": 10.0,
            "observed_depth_m": 1.0,
            "modelled_depth_m": 1.1,
            "quality": "good",
        },
        {
            "observed_flow_l_s": 20.0,
            "modelled_flow_l_s": 20.0,
            "observed_depth_m": 2.0,
            "modelled_depth_m": 1.9,
            "quality": "good",
        },
        {
            "observed_flow_l_s": 30.0,
            "modelled_flow_l_s": 30.0,
            "observed_depth_m": 3.0,
            "modelled_depth_m": 3.0,
            "quality": "suspect",
        },
        {
            "observed_flow_l_s": 999.0,
            "modelled_flow_l_s": 1.0,
            "observed_depth_m": None,
            "modelled_depth_m": None,
            "quality": "bad",
        },
    ]
    result = metrics.evaluate_points(points)
    assert result["points"] == 4
    assert result["good_points"] == 2
    assert result["suspect_points"] == 1
    assert result["bad_points"] == 1
    assert result["flow"]["nse"] == 1.0
    assert result["depth"]["points"] == 2
    assert result["partial"] is True  # fewer than 3 good points
