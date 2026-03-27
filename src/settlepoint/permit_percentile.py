"""Effluent percentile forecasting: log trend plus residual spread.

Method, stated plainly so a regulator can reproduce it: take the
effluent results for the term's determinand inside the lookback
window, fit a least-squares line to the natural log of each result
against days, and treat the residuals as normal with the fitted
residual standard deviation. The projected median at the horizon
is ``exp(intercept + slope * x)``; the projected p-th percentile is
``exp(mu + z_p * sd)`` with ``z_p`` the standard-normal quantile,
and a mean term is judged on the lognormal mean
``exp(mu + sd^2 / 2)``. The breach probability is the fitted
chance that one future result exceeds the limit,
``1 - Phi((ln limit - mu) / sd)``. This builds on the bucketed
linear forecast in ``permit_forecast`` rather than repeating it:
that module projects bucket means, this one projects the
distribution a percentile consent actually binds.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from statistics import NormalDist
from typing import Any

from settlepoint import permit_terms, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.spc import normal_cdf, percentile
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
METHOD = "log_trend_residual"
MIN_RESULTS = 5
MIN_SPAN_DAYS = 14
RISK_BANDS = ("critical", "high", "watch", "low", "unknown")
RUN_STATUSES = ("issued", "verified", "superseded")
_NORMAL = NormalDist()


def z_for_percentile(pct: float) -> float:
    """Standard-normal quantile for a percentile strictly inside 0-100."""
    if not 0.0 < pct < 100.0:
        raise invalid("percentile", "must be between 0 and 100, exclusive")
    return _NORMAL.inv_cdf(pct / 100.0)


def fit_log_trend(points: list[tuple[date, float]]) -> Row:
    """Least-squares fit of ln(value) on days since the first point.

    Non-positive results cannot enter a log fit; they are counted
    as excluded rather than silently dropped or nudged.
    """
    usable = sorted((day, value) for day, value in points if value > 0)
    excluded = len(points) - len(usable)
    if len(usable) < 3:
        return {
            "results_used": len(usable),
            "results_excluded": excluded,
            "span_days": 0,
            "slope_log_per_day": None,
            "intercept_log": None,
            "residual_log_sd": None,
            "first_on": usable[0][0].isoformat() if usable else None,
            "latest_on": usable[-1][0].isoformat() if usable else None,
            "partial": True,
        }
    first = usable[0][0]
    xs = [float((day - first).days) for day, _ in usable]
    ys = [math.log(value) for _, value in usable]
    count = len(xs)
    mean_x = sum(xs) / count
    mean_y = sum(ys) / count
    sxx = sum((x - mean_x) ** 2 for x in xs)
    slope = (
        sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True)) / sxx
        if sxx > 0
        else 0.0
    )
    intercept = mean_y - slope * mean_x
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys, strict=True)]
    sd = math.sqrt(sum(r * r for r in residuals) / (count - 2))
    return {
        "results_used": count,
        "results_excluded": excluded,
        "span_days": (usable[-1][0] - first).days,
        "slope_log_per_day": slope,
        "intercept_log": intercept,
        "residual_log_sd": sd,
        "first_on": first.isoformat(),
        "latest_on": usable[-1][0].isoformat(),
        "partial": count < MIN_RESULTS or (usable[-1][0] - first).days < MIN_SPAN_DAYS,
    }


def breach_probability(mu_log: float, sd_log: float, limit: float) -> float:
    """Percent chance one future result exceeds the limit, fitted model."""
    if limit <= 0:
        raise invalid("limit_value", "must be positive")
    if sd_log <= 1e-12:
        return 100.0 if math.exp(mu_log) >= limit else 0.0
    return round(100.0 * (1.0 - normal_cdf((math.log(limit) - mu_log) / sd_log)), 2)


def risk_band(ratio: float | None, alert_fraction: float, partial: bool) -> str:
    """Band from projected-value/limit ratio against the alert fraction."""
    if ratio is None or partial:
        return "unknown"
    if ratio >= 1.0:
        return "critical"
    if ratio >= alert_fraction:
        return "high"
    if ratio >= 0.7:
        return "watch"
    return "low"


def project(fit: Row, term: Row, as_of: date, horizon_days: int) -> Row:
    """Project the fitted distribution to as_of + horizon for one term."""
    limit = float(term["limit_value"])
    pct = permit_terms.assessment_percentile(term)
    base: Row = {
        "method": METHOD,
        "assessment_percentile": pct,
        "limit_value": limit,
        "alert_fraction": float(term["alert_fraction"]),
        "alert_threshold_value": round(limit * float(term["alert_fraction"]), 6),
        "results_used": fit["results_used"],
        "results_excluded": fit["results_excluded"],
        "span_days": fit["span_days"],
        "slope_log_per_day": (
            round(float(fit["slope_log_per_day"]), 8)
            if fit["slope_log_per_day"] is not None
            else None
        ),
        "residual_log_sd": (
            round(float(fit["residual_log_sd"]), 6) if fit["residual_log_sd"] is not None else None
        ),
    }
    if fit["slope_log_per_day"] is None:
        return {
            **base,
            "projected_value": None,
            "projected_median": None,
            "projected_percentile": None,
            "headroom_pct": None,
            "projected_ratio": None,
            "breach_probability_pct": None,
            "risk_band": "unknown",
            "basis": "fewer than three positive effluent results in the lookback window",
            "partial": True,
        }
    first = specs.parse_date(str(fit["first_on"]), "first_on")
    x_horizon = float((as_of + timedelta(days=horizon_days) - first).days)
    mu = float(fit["intercept_log"]) + float(fit["slope_log_per_day"]) * x_horizon
    sd = float(fit["residual_log_sd"])
    median = math.exp(mu)
    projected_pct = math.exp(mu + z_for_percentile(pct) * sd)
    projected = (
        math.exp(mu + sd * sd / 2.0) if term["limit_kind"] == "mean" else projected_pct
    )
    ratio = projected / limit
    partial = bool(fit["partial"])
    return {
        **base,
        "projected_value": round(projected, 6),
        "projected_median": round(median, 6),
        "projected_percentile": round(projected_pct, 6),
        "headroom_pct": round(100.0 * (limit - projected) / limit, 2),
        "projected_ratio": round(ratio, 6),
        "breach_probability_pct": breach_probability(mu, sd, limit),
        "risk_band": risk_band(ratio, float(term["alert_fraction"]), partial),
        "basis": (
            f"log trend on {fit['results_used']} results over {fit['span_days']}d; "
            f"p{pct:g} = exp(mu + z*sd), sd={sd:.4f} log units"
        ),
        "partial": partial,
    }


def effluent_points(
    store: Store, plant_code: str, parameter: str, unit: str, start: date, end: date
) -> list[tuple[date, float]]:
    """Effluent results for one determinand in (start, end], by day."""
    rows = store.query_all(
        "SELECT date(s.sampled_at) AS sampled_on, r.value FROM samples s"
        " JOIN lab_results r ON r.sample_code = s.code"
        " WHERE s.plant_code = ? AND s.point = 'effluent'"
        " AND r.parameter = ? AND r.unit = ?"
        " AND date(s.sampled_at) > ? AND date(s.sampled_at) <= ?"
        " ORDER BY s.sampled_at, s.code",
        (plant_code, parameter, unit, start.isoformat(), end.isoformat()),
    )
    return [
        (specs.parse_date(str(row["sampled_on"]), "sampled_on"), float(row["value"]))
        for row in rows
    ]


def rolling_percentile(
    points: list[tuple[date, float]], pct: float, as_of: date, window_days: int
) -> Row:
    """Empirical percentile over the trailing window, with prior-window move."""
    current = [value for day, value in points if as_of - timedelta(days=window_days) < day <= as_of]
    prior_end = as_of - timedelta(days=window_days)
    prior = [
        value for day, value in points if prior_end - timedelta(days=window_days) < day <= prior_end
    ]
    current_pct = percentile(current, pct) if current else None
    prior_pct = percentile(prior, pct) if prior else None
    change = (
        round(100.0 * (current_pct - prior_pct) / prior_pct, 2)
        if current_pct is not None and prior_pct
        else None
    )
    return {
        "window_days": window_days,
        "percentile": pct,
        "results": len(current),
        "rolling_percentile": round(current_pct, 6) if current_pct is not None else None,
        "prior_results": len(prior),
        "prior_percentile": round(prior_pct, 6) if prior_pct is not None else None,
        "change_pct": change,
        "partial": not current,
    }


def _term_with_plant(store: Store, term_code: str) -> Row:
    term = permit_terms.get_term(store, term_code)
    permit = store.fetch_code("permits", "permit", str(term["permit_code"]))
    return {**term, "plant_code": permit["plant_code"], "permit_status": permit["status"]}


def _check_horizon(horizon_days: int, lookback_days: int) -> tuple[int, int]:
    horizon = specs.require_int_between(horizon_days, "horizon_days", 1, 730)
    lookback = specs.require_int_between(lookback_days, "lookback_days", 7, 1095)
    return horizon, lookback


def forecast_term(
    store: Store,
    term_code: str,
    horizon_days: int = 90,
    lookback_days: int = 365,
    as_of: str | None = None,
) -> Row:
    """Preview forecast for one term without freezing a run."""
    horizon, lookback = _check_horizon(horizon_days, lookback_days)
    day = specs.as_of_day(as_of)
    term = _term_with_plant(store, term_code)
    points = effluent_points(
        store,
        str(term["plant_code"]),
        str(term["parameter"]),
        str(term["unit"]),
        day - timedelta(days=lookback),
        day,
    )
    fit = fit_log_trend(points)
    projected = project(fit, term, day, horizon)
    rolling = rolling_percentile(
        points, permit_terms.assessment_percentile(term), day, int(term["window_days"])
    )
    flags = []
    if term["status"] != "active":
        flags.append("term_not_active")
    if not permit_terms.term_in_force(term, day):
        flags.append("term_not_in_force")
    if term["permit_status"] != "active":
        flags.append("permit_not_active")
    return {
        "term_code": term["code"],
        "permit_code": term["permit_code"],
        "plant_code": term["plant_code"],
        "parameter": term["parameter"],
        "limit_kind": term["limit_kind"],
        "averaging": term["averaging"],
        "unit": term["unit"],
        "as_of": day.isoformat(),
        "horizon_days": horizon,
        "lookback_days": lookback,
        **projected,
        "rolling": rolling,
        "alert_needed": bool(
            projected["projected_ratio"] is not None
            and float(projected["projected_ratio"]) >= float(term["alert_fraction"])
        ),
        "flags": flags,
        "partial": bool(projected["partial"]) or bool(flags),
    }


def alert_level(ratio: float, alert_fraction: float) -> str | None:
    """Alert level for a projected ratio, or None below the threshold."""
    if ratio >= 1.0:
        return "critical"
    if ratio >= 0.95:
        return "warning"
    if ratio >= alert_fraction:
        return "watch"
    return None


def create_run(
    store: Store,
    actor: str | None,
    code: str,
    term_code: str,
    horizon_days: int = 90,
    lookback_days: int = 365,
    as_of: str | None = None,
    alert_code: str | None = None,
) -> Row:
    """Freeze a forecast run; raise its threshold alert when one is due.

    The alert is only written when the caller supplies an alert
    code, so a preview-style run never invents register entries;
    ``alert_needed`` on the returned row says whether one was due.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    alert = specs.require_code(alert_code) if alert_code else None
    with store.transaction():
        if store.exists("permit_percentile_runs", code):
            raise duplicate("permit percentile run", code)
        outcome = forecast_term(store, term_code, horizon_days, lookback_days, as_of)
        store.execute(
            "INSERT INTO permit_percentile_runs (code, term_code, as_of,"
            " horizon_days, lookback_days, method, assessment_percentile,"
            " projected_value, projected_median, projected_percentile,"
            " slope_log_per_day, residual_log_sd, headroom_pct, projected_ratio,"
            " breach_probability_pct, risk_band, basis, results_used,"
            " results_excluded, rolling_percentile, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
            " 'issued', ?)",
            (
                code,
                outcome["term_code"],
                outcome["as_of"],
                outcome["horizon_days"],
                outcome["lookback_days"],
                outcome["method"],
                outcome["assessment_percentile"],
                outcome["projected_value"],
                outcome["projected_median"],
                outcome["projected_percentile"],
                outcome["slope_log_per_day"],
                outcome["residual_log_sd"],
                outcome["headroom_pct"],
                outcome["projected_ratio"],
                outcome["breach_probability_pct"],
                outcome["risk_band"],
                outcome["basis"],
                outcome["results_used"],
                outcome["results_excluded"],
                outcome["rolling"]["rolling_percentile"],
                specs.format_datetime(specs.now_utc()),
            ),
        )
        raised = None
        ratio = outcome["projected_ratio"]
        if alert and ratio is not None:
            level = alert_level(float(ratio), float(outcome["alert_fraction"]))
            if level is not None:
                if store.exists("permit_forecast_alerts", alert):
                    raise duplicate("permit forecast alert", alert)
                store.execute(
                    "INSERT INTO permit_forecast_alerts (code, term_code, run_code,"
                    " raised_on, level, threshold_fraction, projected_ratio,"
                    " status, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?)",
                    (
                        alert,
                        outcome["term_code"],
                        code,
                        outcome["as_of"],
                        level,
                        outcome["alert_fraction"],
                        ratio,
                        specs.format_datetime(specs.now_utc()),
                    ),
                )
                raised = alert
        store.audit(actor, "create", "permit_percentile_run", code, str(outcome["term_code"]))
    run = get_run(store, code)
    return {
        **run,
        "alert_needed": outcome["alert_needed"],
        "alert_raised": raised,
        "partial": outcome["partial"],
    }


def get_run(store: Store, code: str) -> Row:
    return store.fetch_code("permit_percentile_runs", "permit percentile run", code)


def list_runs(store: Store, term_code: str | None = None, status: str | None = None) -> list[Row]:
    term = specs.optional_code(term_code, "term")
    state = specs.optional_choice(status, RUN_STATUSES, "status")
    return store.query_all(
        "SELECT r.*, t.permit_code, t.parameter, t.limit_kind, t.limit_value, t.unit"
        " FROM permit_percentile_runs r"
        " JOIN permit_limit_terms t ON t.code = r.term_code"
        " WHERE (? IS NULL OR r.term_code = ?) AND (? IS NULL OR r.status = ?)"
        " ORDER BY r.as_of, r.code",
        (term, term, state, state),
    )


def supersede_run(store: Store, actor: str | None, code: str) -> Row:
    actor = require_actor(actor)
    with store.transaction():
        run = get_run(store, code)
        if run["status"] == "verified":
            raise invalid("status", "a verified run is evidence and cannot be superseded")
        store.execute(
            "UPDATE permit_percentile_runs SET status = 'superseded' WHERE code = ?", (run["code"],)
        )
        store.audit(actor, "supersede", "permit_percentile_run", str(run["code"]), "")
    return get_run(store, code)


def horizon_table(
    store: Store,
    term_code: str,
    horizons: tuple[int, ...] = (30, 60, 90, 180, 365),
    lookback_days: int = 365,
    as_of: str | None = None,
) -> Row:
    """Projected value, headroom and risk at several horizons at once.

    One fit, several horizons: the slope is the story, so the table
    shows when the projected percentile crosses the alert threshold
    and the limit itself rather than forcing repeated forecasts.
    """
    if not horizons or any(horizon < 1 or horizon > 730 for horizon in horizons):
        raise invalid("horizons", "each horizon must be between 1 and 730 days")
    day = specs.as_of_day(as_of)
    term = _term_with_plant(store, term_code)
    points = effluent_points(
        store,
        str(term["plant_code"]),
        str(term["parameter"]),
        str(term["unit"]),
        day - timedelta(days=specs.require_int_between(lookback_days, "lookback_days", 7, 1095)),
        day,
    )
    fit = fit_log_trend(points)
    rows: list[Row] = []
    for horizon in sorted(set(horizons)):
        projected = project(fit, term, day, horizon)
        rows.append(
            {
                "horizon_days": horizon,
                "projected_value": projected["projected_value"],
                "headroom_pct": projected["headroom_pct"],
                "projected_ratio": projected["projected_ratio"],
                "breach_probability_pct": projected["breach_probability_pct"],
                "risk_band": projected["risk_band"],
            }
        )
    crossing = next(
        (row["horizon_days"] for row in rows if (row["projected_ratio"] or 0) >= 1.0),
        None,
    )
    alert_crossing = next(
        (
            row["horizon_days"]
            for row in rows
            if (row["projected_ratio"] or 0) >= float(term["alert_fraction"])
        ),
        None,
    )
    return {
        "term_code": term["code"],
        "parameter": term["parameter"],
        "limit_value": float(term["limit_value"]),
        "unit": term["unit"],
        "as_of": day.isoformat(),
        "rows": rows,
        "alert_crossing_horizon_days": alert_crossing,
        "limit_crossing_horizon_days": crossing,
        "partial": bool(fit["partial"]),
    }
