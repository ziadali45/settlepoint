"""Fit metrics and confidence grading for hydraulic calibration.

Stated model, repeated in every evaluation payload: errors are
modelled minus observed. Bias is the mean error; PBIAS is the
summed error as a percentage of summed observed (positive means
the model over-predicts volume). RMSE and MAE are in the series
units, with RMSE also stated against mean observed so events of
different size compare. Nash-Sutcliffe efficiency is
1 - SSE/SST against the observed mean (1 is perfect, 0 means the
observed mean predicts as well as the model, negative is worse).
Kling-Gupta efficiency combines correlation, variability ratio
and bias ratio. Only good-quality points enter the metrics;
suspect and bad points are counted and reported, never silently
dropped. Depth is judged with the same arithmetic on its own
series. Grades are stated thresholds over NSE, |PBIAS| and
RMSE-as-share-of-mean, applied identically to calibration and
verification events so the two are directly comparable.
"""

from __future__ import annotations

import math
import statistics
from typing import Any

Row = dict[str, Any]
MODEL = (
    "error=modelled-observed; NSE=1-SSE/SST vs observed mean;"
    " PBIAS=100*sum(error)/sum(observed); KGE from correlation,"
    " variability and bias ratios; good points only"
)
MIN_GRADE_POINTS = 3
# grade -> (minimum NSE, maximum |PBIAS| %, maximum RMSE % of mean)
GRADE_BANDS: tuple[tuple[str, float, float, float], ...] = (
    ("A", 0.75, 10.0, 15.0),
    ("B", 0.65, 15.0, 20.0),
    ("C", 0.50, 25.0, 30.0),
    ("D", 0.00, 40.0, 50.0),
)
CONFIDENCE = {"A": "high", "B": "good", "C": "moderate", "D": "low", "E": "poor"}


def _correlation(observed: list[float], modelled: list[float]) -> float | None:
    if len(observed) < 2:
        return None
    mean_obs = statistics.fmean(observed)
    mean_mod = statistics.fmean(modelled)
    covariance = sum(
        (obs - mean_obs) * (mod - mean_mod) for obs, mod in zip(observed, modelled, strict=True)
    )
    spread_obs = math.sqrt(sum((obs - mean_obs) ** 2 for obs in observed))
    spread_mod = math.sqrt(sum((mod - mean_mod) ** 2 for mod in modelled))
    if spread_obs == 0 or spread_mod == 0:
        return None
    return covariance / (spread_obs * spread_mod)


def series_metrics(observed: list[float], modelled: list[float]) -> Row:
    """Bias, scatter, NSE, KGE and peak error for one paired series."""
    if len(observed) != len(modelled):
        raise ValueError("observed and modelled series must pair up")
    if not observed:
        return {
            "points": 0,
            "mean_observed": None,
            "mean_modelled": None,
            "bias": None,
            "pbias_pct": None,
            "mae": None,
            "rmse": None,
            "rmse_pct_of_mean": None,
            "nse": None,
            "r_squared": None,
            "kge": None,
            "peak_observed": None,
            "peak_modelled": None,
            "peak_error_pct": None,
            "volume_ratio": None,
            "within_10pct_pct": None,
        }
    errors = [mod - obs for obs, mod in zip(observed, modelled, strict=True)]
    mean_obs = statistics.fmean(observed)
    mean_mod = statistics.fmean(modelled)
    sse = sum(error * error for error in errors)
    sst = sum((obs - mean_obs) ** 2 for obs in observed)
    correlation = _correlation(observed, modelled)
    rmse = math.sqrt(sse / len(errors))
    peak_obs = max(observed)
    peak_mod = max(modelled)
    return {
        "points": len(observed),
        "mean_observed": round(mean_obs, 4),
        "mean_modelled": round(mean_mod, 4),
        "bias": round(statistics.fmean(errors), 4),
        "pbias_pct": round(100.0 * sum(errors) / sum(observed), 2) if sum(observed) else None,
        "mae": round(statistics.fmean(abs(error) for error in errors), 4),
        "rmse": round(rmse, 4),
        "rmse_pct_of_mean": round(100.0 * rmse / mean_obs, 2) if mean_obs else None,
        "nse": round(1.0 - sse / sst, 4) if sst else None,
        "r_squared": round(correlation * correlation, 4) if correlation is not None else None,
        "kge": _kge(observed, modelled, correlation),
        "peak_observed": round(peak_obs, 4),
        "peak_modelled": round(peak_mod, 4),
        "peak_error_pct": round(100.0 * (peak_mod - peak_obs) / peak_obs, 2) if peak_obs else None,
        "volume_ratio": round(sum(modelled) / sum(observed), 4) if sum(observed) else None,
        "within_10pct_pct": _within_tolerance(observed, modelled),
    }


def _within_tolerance(observed: list[float], modelled: list[float]) -> float | None:
    paired = [(obs, mod) for obs, mod in zip(observed, modelled, strict=True) if obs > 0]
    if not paired:
        return None
    inside = sum(1 for obs, mod in paired if abs(mod - obs) <= 0.1 * obs)
    return round(100.0 * inside / len(paired), 1)


def _kge(observed: list[float], modelled: list[float], correlation: float | None) -> float | None:
    if correlation is None or len(observed) < 2:
        return None
    mean_obs = statistics.fmean(observed)
    if mean_obs == 0:
        return None
    sd_obs = statistics.pstdev(observed)
    if sd_obs == 0:
        return None
    alpha = statistics.pstdev(modelled) / sd_obs
    beta = statistics.fmean(modelled) / mean_obs
    distance = math.sqrt((correlation - 1) ** 2 + (alpha - 1) ** 2 + (beta - 1) ** 2)
    return round(1.0 - distance, 4)
