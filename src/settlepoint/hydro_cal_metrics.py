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

from settlepoint import hydro_cal_events, hydro_cal_points
from settlepoint.store import Store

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


def grade_metrics(metrics: Row) -> Row:
    """Confidence grade from stated NSE/PBIAS/RMSE bands.

    A series too short, constant (NSE undefined) or with no
    observed volume is ungraded rather than flattered: the grade
    is evidence for decisions, so absence of evidence says so.
    """
    nse = metrics["nse"]
    pbias = metrics["pbias_pct"]
    rmse_pct = metrics["rmse_pct_of_mean"]
    if int(metrics["points"]) < MIN_GRADE_POINTS or nse is None or pbias is None:
        return {"grade": "ungraded", "confidence": "insufficient_data", "graded": False}
    for grade, min_nse, max_pbias, max_rmse in GRADE_BANDS:
        if nse >= min_nse and abs(pbias) <= max_pbias and (rmse_pct or 0.0) <= max_rmse:
            return {"grade": grade, "confidence": CONFIDENCE[grade], "graded": True}
    return {"grade": "E", "confidence": CONFIDENCE["E"], "graded": True}


def _series(points: list[Row], observed_key: str, modelled_key: str) -> tuple[list[float], ...]:
    paired = [point for point in points if point[observed_key] is not None]
    return (
        [float(point[observed_key]) for point in paired],
        [float(point[modelled_key]) for point in paired],
    )


def evaluate_points(points: list[Row]) -> Row:
    """Flow and depth metrics over the good points of a series."""
    good = [point for point in points if point["quality"] == "good"]
    flow = series_metrics(*_series(good, "observed_flow_l_s", "modelled_flow_l_s"))
    depth_observed, depth_modelled = _series(good, "observed_depth_m", "modelled_depth_m")
    depth = series_metrics(depth_observed, depth_modelled) if depth_observed else None
    return {
        "points": len(points),
        "good_points": len(good),
        "suspect_points": sum(1 for point in points if point["quality"] == "suspect"),
        "bad_points": sum(1 for point in points if point["quality"] == "bad"),
        "flow": flow,
        "depth": depth,
        **grade_metrics(flow),
        "depth_grade": grade_metrics(depth)["grade"] if depth else None,
        "partial": len(good) < MIN_GRADE_POINTS,
        "model": MODEL,
    }


def evaluate_event(store: Store, code: str) -> Row:
    """Judge one event: metrics, grade and its frozen status."""
    event = hydro_cal_events.get_event(store, code)
    points = hydro_cal_points.list_points(store, str(event["code"]))
    return {
        "event_code": event["code"],
        "model_code": event["model_code"],
        "catchment_code": event["catchment_code"],
        "plant_code": event["plant_code"],
        "kind": event["kind"],
        "monitor_code": event["monitor_code"],
        "monitor_kind": event["monitor_kind"],
        "started_on": event["started_on"],
        "ended_on": event["ended_on"],
        "rainfall_mm": event["rainfall_mm"],
        "status": event["status"],
        **evaluate_points(points),
    }


def pooled_metrics(store: Store, event_codes: list[str]) -> Row:
    """Metrics over several events pooled point by point.

    Pooling points (not averaging event metrics) weights each
    observation equally, so a long storm counts for more than a
    short one, which is how the evidence actually arrived.
    """
    points: list[Row] = []
    for code in event_codes:
        points.extend(hydro_cal_points.list_points(store, code))
    return {"events": len(event_codes), **evaluate_points(points)}
