"""CLI handlers for permit and sampling compliance commands.

Permit, sample, sampling-schedule and compliance-check handlers
live here, mirroring ``cli_parser_compliance``.
"""

from __future__ import annotations

from settlepoint import compliance, compliance_stats, renewal_forecast, renewals
from settlepoint.cli_support import Handler, call, call_negative

COMPLIANCE_HANDLERS: dict[str, Handler] = {
    "permit_add": call(
        compliance.create_permit, "actor", "code", "plant", "authority", "issued_on", "expires_on"
    ),
    "permit_list": call(compliance.list_permits, "plant", "status"),
    "permit_status": call(compliance.set_permit_status, "actor", "code", "status"),
    "permit_limit_add": call(
        compliance.add_permit_limit,
        "actor",
        "permit",
        "parameter",
        "limit_value",
        "unit",
        "averaging",
    ),
    "permit_limits": call(compliance.list_permit_limits, "permit"),
    "permit_renewal_add": call(
        renewals.create_renewal, "actor", "code", "permit", "requested_expires_on"
    ),
    "permit_renewals": call(renewals.list_renewals, "permit", "status"),
    "permit_renewal_transition": call_negative(
        renewals.transition_renewal,
        lambda r: r["status"] == "rejected",
        "actor",
        "code",
        "status",
        on_date="on_date",
        note="note",
    ),
    "permit_expiring": call_negative(
        renewals.permits_expiring,
        lambda rows: any(row["open_renewal"] is None for row in rows),
        "within_days",
        as_of="as_of",
    ),
    "permit_renewal_forecast": call_negative(
        renewal_forecast.renewal_forecast,
        lambda r: r["urgent"] > 0,
        "as_of",
        lead_days="lead_days",
        buffer_days="buffer_days",
        horizon_days="horizon_days",
    ),
    "permit_renewal_worklist": call_negative(
        renewal_forecast.renewal_worklist,
        lambda r: r["not_started_count"] > 0,
        "as_of",
        lead_days="lead_days",
        buffer_days="buffer_days",
        within_days="within_days",
    ),
    "permit_statistics": call_negative(
        compliance_stats.compliance_statistics,
        lambda r: r["partial"] or r["percentile_compliant"] is False or r["rolling_breaches"] > 0,
        "code",
        "parameter",
        percentile_standard="percentile",
        rolling_window="rolling_window",
        since="since",
        until="until",
    ),
}
