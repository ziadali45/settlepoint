"""Effluent percentile forecasting: gathering results, freezing runs.

The statistical model itself (log trend, residual spread,
projection, breach probability and banding) lives in
``permit_percentile_model``; this module reads the effluent
results for a term's determinand inside the lookback window,
previews a forecast, freezes issued runs and raises their
threshold alerts. It builds on the bucketed linear forecast in
``permit_forecast`` rather than repeating it: that module
projects bucket means, this one projects the distribution a
percentile consent actually binds.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from settlepoint import permit_percentile_model, permit_terms, queries, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.spc_stats import percentile
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
RUN_STATUSES = ("issued", "verified", "superseded")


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
    fit = permit_percentile_model.fit_log_trend(points)
    projected = permit_percentile_model.project(fit, term, day, horizon)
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
            level = permit_percentile_model.alert_level(
                float(ratio), float(outcome["alert_fraction"])
            )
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
    return queries.code_choice_rows(
        store,
        "SELECT r.*, t.permit_code, t.parameter, t.limit_kind, t.limit_value, t.unit"
        " FROM permit_percentile_runs r"
        " JOIN permit_limit_terms t ON t.code = r.term_code"
        " WHERE (? IS NULL OR r.term_code = ?) AND (? IS NULL OR r.status = ?)"
        " ORDER BY r.as_of, r.code",
        term_code,
        "term",
        status,
        RUN_STATUSES,
        "status",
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
