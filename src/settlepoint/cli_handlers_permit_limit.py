"""Handlers for permit-limit forecasting depth commands."""

from __future__ import annotations

from settlepoint import (
    permit_accuracy,
    permit_accuracy_reports,
    permit_alerts,
    permit_percentile,
    permit_terms,
)
from settlepoint.cli_support import Handler, call, call_negative

PERMIT_LIMIT_HANDLERS: dict[str, Handler] = {
    "permit_limit_term_add": call(
        permit_terms.create_term,
        "actor",
        "code",
        "permit",
        "parameter",
        "limit_value",
        "unit",
        "effective_from",
        limit_kind="limit_kind",
        percentile="percentile",
        averaging="averaging",
        window_days="window_days",
        alert_fraction="alert_fraction",
        effective_to="effective_to",
        note="note",
    ),
    "permit_limit_term_list": call(
        permit_terms.list_terms, "permit", "parameter", "status", limit_kind="limit_kind"
    ),
    "permit_limit_term_show": call(permit_terms.get_term, "code"),
    "permit_limit_term_status": call_negative(
        permit_terms.set_term_status,
        lambda r: r["status"] in ("superseded", "retired"),
        "actor",
        "code",
        "status",
    ),
    "permit_limit_register_summary": call_negative(
        permit_terms.register_summary, "partial", "plant", "as_of"
    ),
    "permit_limit_forecast": call_negative(
        permit_percentile.forecast_term,
        lambda r: r["partial"] or r["alert_needed"],
        "term",
        horizon_days="horizon_days",
        lookback_days="lookback_days",
        as_of="as_of",
    ),
    "permit_limit_run_add": call_negative(
        permit_percentile.create_run,
        lambda r: r["partial"] or r["alert_needed"],
        "actor",
        "code",
        "term",
        horizon_days="horizon_days",
        lookback_days="lookback_days",
        as_of="as_of",
        alert_code="alert_code",
    ),
    "permit_limit_run_list": call(permit_percentile.list_runs, "term", "status"),
    "permit_limit_run_show": call(permit_percentile.get_run, "code"),
    "permit_limit_run_supersede": call(permit_percentile.supersede_run, "actor", "code"),
    "permit_limit_verify": call_negative(
        permit_accuracy.verify_run,
        lambda r: r["verdict"] != "accurate",
        "actor",
        "code",
        "run",
        verified_on="verified_on",
    ),
    "permit_limit_verification_list": call(permit_accuracy.list_verifications, "term", "verdict"),
    "permit_limit_accuracy": call_negative(
        permit_accuracy.accuracy_summary, "partial", "plant", "permit"
    ),
    "permit_limit_headroom": call_negative(
        permit_accuracy_reports.headroom_report,
        lambda r: r["partial"] or any(e["risk_band"] in ("critical", "high") for e in r["entries"]),
        "plant",
        "as_of",
    ),
    "permit_limit_risk_register": call_negative(
        permit_accuracy_reports.risk_register,
        lambda r: r["partial"] or r["open_alerts"] > 0,
        "plant",
        "as_of",
    ),
    "permit_limit_alert_list": call_negative(
        permit_alerts.list_alerts,
        lambda rows: any(r["status"] == "open" for r in rows),
        "term",
        "status",
        "level",
    ),
    "permit_limit_alert_status": call_negative(
        permit_alerts.set_alert_status,
        lambda r: r["status"] == "open",
        "actor",
        "code",
        "status",
        on_date="on_date",
        alert_note="note",
    ),
}
