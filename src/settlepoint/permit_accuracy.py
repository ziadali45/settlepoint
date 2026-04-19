"""Forecast accuracy, headroom reporting and alert handling.

A forecast that is never checked is an opinion. Verifying a run
compares its projected percentile with the empirical percentile of
the effluent results that actually arrived in the horizon window,
and the accuracy summary aggregates those errors per term and
permit: mean signed percentage error (bias), mean absolute
percentage error, and how often the projection landed within
twenty percent of what happened. Headroom and risk-register
reports read the latest issued run per in-force term so the
tightest consent is always the first line.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import permit_percentile, permit_terms, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.spc import percentile
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
ALERT_LEVELS = ("watch", "warning", "critical")
ALERT_STATUSES = ("open", "acknowledged", "resolved")
ALERT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("acknowledged", "resolved"),
    "acknowledged": ("resolved",),
    "resolved": (),
}
VERDICTS = ("accurate", "over_forecast", "under_forecast", "insufficient_data")
MIN_VERIFY_RESULTS = 3


def verdict_for(pct_error: float | None) -> str:
    """Classify signed percentage error; actual below forecast is over."""
    if pct_error is None:
        return "insufficient_data"
    if abs(pct_error) <= 20.0:
        return "accurate"
    return "under_forecast" if pct_error > 0 else "over_forecast"


def verify_run(
    store: Store, actor: str | None, code: str, run_code: str, verified_on: str | None = None
) -> Row:
    """Score one issued run against results in its horizon window.

    The window is (as_of, as_of + horizon]; verifying early scores
    the results that exist so far and says how many were used, so
    a thin verification is visible rather than silently final.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.as_of_day(verified_on)
    with store.transaction():
        if store.exists("permit_run_verifications", code):
            raise duplicate("permit run verification", code)
        run = permit_percentile.get_run(store, run_code)
        if run["status"] == "verified":
            raise invalid("run", "run is already verified")
        if run["status"] == "superseded":
            raise invalid("run", "a superseded run cannot be verified")
        term = permit_terms.get_term(store, str(run["term_code"]))
        permit = store.fetch_code("permits", "permit", str(term["permit_code"]))
        as_of = specs.parse_date(str(run["as_of"]), "as_of")
        window_end = min(day, as_of + timedelta(days=int(run["horizon_days"])))
        if window_end <= as_of:
            raise invalid("verified_on", "must be after the run as_of date")
        points = permit_percentile.effluent_points(
            store,
            str(permit["plant_code"]),
            str(term["parameter"]),
            str(term["unit"]),
            as_of,
            window_end,
        )
        values = [value for _, value in points]
        pct = float(run["assessment_percentile"])
        actual_pct = percentile(values, pct) if values else None
        actual_median = percentile(values, 50.0) if values else None
        projected = run["projected_value"]
        enough = len(values) >= MIN_VERIFY_RESULTS and projected is not None
        error = (
            round(actual_pct - float(projected), 6) if enough and actual_pct is not None else None
        )
        pct_error = (
            round(100.0 * error / float(projected), 2)
            if error is not None and float(projected) > 0
            else None
        )
        store.execute(
            "INSERT INTO permit_run_verifications (code, run_code, term_code,"
            " verified_on, window_start, window_end, actual_percentile,"
            " actual_median, actual_max, results_used, error_value, pct_error,"
            " within_20pct, verdict, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                run["code"],
                term["code"],
                day.isoformat(),
                (as_of + timedelta(days=1)).isoformat(),
                window_end.isoformat(),
                round(actual_pct, 6) if actual_pct is not None else None,
                round(actual_median, 6) if actual_median is not None else None,
                max(values) if values else None,
                len(values),
                error,
                pct_error,
                int(abs(pct_error) <= 20.0) if pct_error is not None else None,
                verdict_for(pct_error),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.execute(
            "UPDATE permit_percentile_runs SET status = 'verified' WHERE code = ?", (run["code"],)
        )
        store.audit(actor, "verify", "permit_percentile_run", str(run["code"]), code)
    return get_verification(store, code)


def get_verification(store: Store, code: str) -> Row:
    return store.fetch_code("permit_run_verifications", "permit run verification", code)


def list_verifications(
    store: Store, term_code: str | None = None, verdict: str | None = None
) -> list[Row]:
    term = specs.optional_code(term_code, "term")
    state = specs.optional_choice(verdict, VERDICTS, "verdict")
    return store.query_all(
        "SELECT v.*, r.as_of AS run_as_of, r.projected_value, t.permit_code,"
        " t.parameter, t.unit FROM permit_run_verifications v"
        " JOIN permit_percentile_runs r ON r.code = v.run_code"
        " JOIN permit_limit_terms t ON t.code = v.term_code"
        " WHERE (? IS NULL OR v.term_code = ?) AND (? IS NULL OR v.verdict = ?)"
        " ORDER BY v.verified_on, v.code",
        (term, term, state, state),
    )


def _accuracy_block(rows: list[Row]) -> Row:
    scored = [row for row in rows if row["pct_error"] is not None]
    errors = [float(row["pct_error"]) for row in scored]
    verdicts = dict.fromkeys(VERDICTS, 0)
    for row in rows:
        verdicts[str(row["verdict"])] += 1
    return {
        "verifications": len(rows),
        "scored": len(scored),
        "bias_pct": round(sum(errors) / len(errors), 2) if errors else None,
        "mape_pct": (
            round(sum(abs(error) for error in errors) / len(errors), 2) if errors else None
        ),
        "within_20pct": sum(1 for row in scored if row["within_20pct"]),
        "within_20pct_rate": (
            round(100.0 * sum(1 for row in scored if row["within_20pct"]) / len(scored), 2)
            if scored
            else None
        ),
        "verdicts": verdicts,
        "partial": not scored,
    }


def accuracy_summary(
    store: Store, plant_code: str | None = None, permit_code: str | None = None
) -> Row:
    """Bias, MAPE and hit rate overall and per determinand."""
    plant = specs.optional_code(plant_code, "plant")
    permit = specs.optional_code(permit_code, "permit")
    rows = store.query_all(
        "SELECT v.pct_error, v.within_20pct, v.verdict, t.parameter,"
        " t.permit_code FROM permit_run_verifications v"
        " JOIN permit_limit_terms t ON t.code = v.term_code"
        " JOIN permits p ON p.code = t.permit_code"
        " WHERE (? IS NULL OR p.plant_code = ?) AND (? IS NULL OR t.permit_code = ?)"
        " ORDER BY t.parameter, v.verified_on, v.code",
        (plant, plant, permit, permit),
    )
    by_parameter: dict[str, list[Row]] = {}
    for row in rows:
        by_parameter.setdefault(str(row["parameter"]), []).append(row)
    overall = _accuracy_block(rows)
    return {
        "plant_code": plant,
        "permit_code": permit,
        **overall,
        "by_parameter": [
            {"parameter": name, **_accuracy_block(group)}
            for name, group in sorted(by_parameter.items())
        ],
    }


def _latest_runs(store: Store, plant: str | None, day: Any) -> list[Row]:
    terms = permit_terms.effective_terms(store, day.isoformat(), plant)
    entries: list[Row] = []
    for term in terms:
        run = store.query_one(
            "SELECT * FROM permit_percentile_runs WHERE term_code = ?"
            " AND status != 'superseded' ORDER BY as_of DESC, code DESC LIMIT 1",
            (term["code"],),
        )
        entries.append({"term": term, "run": run})
    return entries


def headroom_report(store: Store, plant_code: str | None = None, as_of: str | None = None) -> Row:
    """Latest projected headroom per in-force term, tightest first."""
    day = specs.as_of_day(as_of)
    plant = specs.optional_code(plant_code, "plant")
    entries: list[Row] = []
    for pair in _latest_runs(store, plant, day):
        term, run = pair["term"], pair["run"]
        entries.append(
            {
                "term_code": term["code"],
                "permit_code": term["permit_code"],
                "plant_code": term["plant_code"],
                "parameter": term["parameter"],
                "limit_kind": term["limit_kind"],
                "limit_value": float(term["limit_value"]),
                "unit": term["unit"],
                "alert_threshold_value": round(
                    float(term["limit_value"]) * float(term["alert_fraction"]), 6
                ),
                "run_code": run["code"] if run else None,
                "run_as_of": run["as_of"] if run else None,
                "projected_value": run["projected_value"] if run else None,
                "headroom_pct": run["headroom_pct"] if run else None,
                "projected_ratio": run["projected_ratio"] if run else None,
                "risk_band": run["risk_band"] if run else "unknown",
                "partial": run is None or run["projected_value"] is None,
            }
        )
    entries.sort(
        key=lambda entry: (
            entry["headroom_pct"] is None,
            float(entry["headroom_pct"]) if entry["headroom_pct"] is not None else 0.0,
            str(entry["term_code"]),
        )
    )
    return {
        "as_of": day.isoformat(),
        "plant_code": plant,
        "entries": entries,
        "tightest": entries[0] if entries else None,
        "partial": not entries or any(entry["partial"] for entry in entries),
    }


def risk_register(store: Store, plant_code: str | None = None, as_of: str | None = None) -> Row:
    """Breach-risk scoring per consent: worst in-force term per permit.

    A permit's score is its worst term's projected ratio, stated
    with the basis of that run, so the register never averages a
    critical determinand away behind comfortable ones.
    """
    report = headroom_report(store, plant_code, as_of)
    by_permit: dict[str, list[Row]] = {}
    for entry in report["entries"]:
        by_permit.setdefault(str(entry["permit_code"]), []).append(entry)
    band_rank = {band: index for index, band in enumerate(permit_percentile.RISK_BANDS)}
    permits: list[Row] = []
    for permit_code, entries in by_permit.items():
        worst = min(
            entries,
            key=lambda entry: (
                band_rank[str(entry["risk_band"])],
                entry["headroom_pct"] is None,
                float(entry["headroom_pct"]) if entry["headroom_pct"] is not None else 0.0,
            ),
        )
        counts = dict.fromkeys(permit_percentile.RISK_BANDS, 0)
        for entry in entries:
            counts[str(entry["risk_band"])] += 1
        permits.append(
            {
                "permit_code": permit_code,
                "plant_code": worst["plant_code"],
                "terms": len(entries),
                "worst_term_code": worst["term_code"],
                "worst_parameter": worst["parameter"],
                "risk_band": worst["risk_band"],
                "projected_ratio": worst["projected_ratio"],
                "headroom_pct": worst["headroom_pct"],
                "basis": (
                    f"worst of {len(entries)} in-force terms by projected "
                    f"ratio to limit ({worst['parameter']})"
                ),
                "band_counts": counts,
                "partial": any(entry["partial"] for entry in entries),
            }
        )
    permits.sort(
        key=lambda row: (
            band_rank[str(row["risk_band"])],
            row["headroom_pct"] is None,
            float(row["headroom_pct"]) if row["headroom_pct"] is not None else 0.0,
            str(row["permit_code"]),
        )
    )
    open_alerts = store.query_one_required(
        "SELECT COUNT(*) AS n FROM permit_forecast_alerts WHERE status = 'open'"
    )
    return {
        "as_of": report["as_of"],
        "plant_code": report["plant_code"],
        "permits": permits,
        "open_alerts": int(open_alerts["n"]),
        "partial": report["partial"],
    }


def list_alerts(
    store: Store, term_code: str | None = None, status: str | None = None, level: str | None = None
) -> list[Row]:
    term = specs.optional_code(term_code, "term")
    state = specs.optional_choice(status, ALERT_STATUSES, "status")
    severity = specs.optional_choice(level, ALERT_LEVELS, "level")
    return store.query_all(
        "SELECT a.*, t.permit_code, t.parameter, t.limit_value, t.unit"
        " FROM permit_forecast_alerts a"
        " JOIN permit_limit_terms t ON t.code = a.term_code"
        " WHERE (? IS NULL OR a.term_code = ?) AND (? IS NULL OR a.status = ?)"
        " AND (? IS NULL OR a.level = ?)"
        " ORDER BY a.raised_on, a.code",
        (term, term, state, state, severity, severity),
    )


def set_alert_status(
    store: Store,
    actor: str | None,
    code: str,
    status: str,
    on_date: str | None = None,
    note: str = "",
) -> Row:
    """Acknowledge or resolve an alert, stamping who and when."""
    actor = require_actor(actor)
    status = specs.require_choice(status, ALERT_STATUSES, "status")
    day = specs.as_of_day(on_date)
    with store.transaction():
        alert = store.fetch_code("permit_forecast_alerts", "permit forecast alert", code)
        specs.require_transition(
            "permit forecast alert", ALERT_TRANSITIONS, str(alert["status"]), status
        )
        if status == "acknowledged":
            store.execute(
                "UPDATE permit_forecast_alerts SET status = ?, acknowledged_by = ?,"
                " acknowledged_on = ?, note = ? WHERE code = ?",
                (status, actor, day.isoformat(), specs.optional_text(note, "note"), code),
            )
        else:
            store.execute(
                "UPDATE permit_forecast_alerts SET status = ?, resolved_on = ?,"
                " note = ? WHERE code = ?",
                (status, day.isoformat(), specs.optional_text(note, "note"), code),
            )
        store.audit(actor, "status", "permit_forecast_alert", code, f"{alert['status']}->{status}")
    return store.fetch_code("permit_forecast_alerts", "permit forecast alert", code)


def alert_summary(store: Store, plant_code: str | None = None) -> Row:
    """Open alert burden by level and status, oldest open alert first."""
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT a.level, a.status, a.raised_on, a.code FROM permit_forecast_alerts a"
        " JOIN permit_limit_terms t ON t.code = a.term_code"
        " JOIN permits p ON p.code = t.permit_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " ORDER BY a.raised_on, a.code",
        (plant, plant),
    )
    by_level = dict.fromkeys(ALERT_LEVELS, 0)
    by_status = dict.fromkeys(ALERT_STATUSES, 0)
    oldest_open: Row | None = None
    for row in rows:
        by_level[str(row["level"])] += 1
        by_status[str(row["status"])] += 1
        if row["status"] == "open" and oldest_open is None:
            oldest_open = {"code": row["code"], "raised_on": row["raised_on"]}
    return {
        "plant_code": plant,
        "alerts": len(rows),
        "open": by_status["open"],
        "by_level": by_level,
        "by_status": by_status,
        "oldest_open": oldest_open,
        "partial": not rows,
    }


def horizon_table(
    store: Store,
    term_code: str,
    horizons: tuple[int, ...] = (30, 60, 90, 180, 365),
    lookback_days: int = 365,
    as_of: str | None = None,
) -> Row:
    """Projected value, headroom and risk at several horizons at once.

    The slope is the story, so the table shows at which horizon the
    projected percentile crosses the alert threshold and the limit
    itself, rather than forcing repeated single-horizon forecasts.
    """
    if not horizons or any(horizon < 1 or horizon > 730 for horizon in horizons):
        raise invalid("horizons", "each horizon must be between 1 and 730 days")
    rows: list[Row] = []
    first: Row | None = None
    for horizon in sorted(set(horizons)):
        outcome = permit_percentile.forecast_term(store, term_code, horizon, lookback_days, as_of)
        first = first or outcome
        rows.append(
            {
                "horizon_days": horizon,
                "projected_value": outcome["projected_value"],
                "headroom_pct": outcome["headroom_pct"],
                "projected_ratio": outcome["projected_ratio"],
                "breach_probability_pct": outcome["breach_probability_pct"],
                "risk_band": outcome["risk_band"],
            }
        )
    if first is None:
        raise invalid("horizons", "each horizon must be between 1 and 730 days")
    alert_fraction = float(first["alert_fraction"])
    return {
        "term_code": first["term_code"],
        "parameter": first["parameter"],
        "limit_value": first["limit_value"],
        "unit": first["unit"],
        "as_of": first["as_of"],
        "rows": rows,
        "alert_crossing_horizon_days": next(
            (r["horizon_days"] for r in rows if (r["projected_ratio"] or 0) >= alert_fraction), None
        ),
        "limit_crossing_horizon_days": next(
            (r["horizon_days"] for r in rows if (r["projected_ratio"] or 0) >= 1.0), None
        ),
        "partial": bool(first["partial"]),
    }
