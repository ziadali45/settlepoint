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
    store: Store,
    actor: str | None,
    code: str,
    run_code: str,
    verified_on: str | None = None,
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
            round(actual_pct - float(projected), 6)
            if enough and actual_pct is not None
            else None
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
            "UPDATE permit_percentile_runs SET status = 'verified' WHERE code = ?",
            (run["code"],),
        )
        store.audit(actor, "verify", "permit_percentile_run", str(run["code"]), code)
    return get_verification(store, code)


def get_verification(store: Store, code: str) -> Row:
    return store.fetch_code("permit_run_verifications", "permit run verification", code)
