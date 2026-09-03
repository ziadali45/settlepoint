"""CLI handlers for permit and sampling compliance commands.

Permit, sample, sampling-schedule and compliance-check handlers
live here, mirroring ``cli_parser_compliance``.
"""

from __future__ import annotations

import argparse

from settlepoint import (
    compliance,
    compliance_samples,
    compliance_stats,
    lab_qa,
    renewal_forecast,
    renewals,
    sampling,
)
from settlepoint.cli_support import Handler, Result, call, call_negative, ok
from settlepoint.store import Store


def schedule_deactivate(store: Store, args: argparse.Namespace) -> Result:
    return ok(sampling.set_schedule_active(store, args.actor, args.code, False))


def schedule_activate(store: Store, args: argparse.Namespace) -> Result:
    return ok(sampling.set_schedule_active(store, args.actor, args.code, True))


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
    "sample_add": call(
        compliance_samples.create_sample,
        "actor",
        "code",
        "plant",
        "point",
        "sampled_at",
        "sampler",
        unit_code="unit",
    ),
    "sample_list": call(compliance_samples.list_samples, "plant", "point", "limit"),
    "result_add": call(
        compliance_samples.add_result, "actor", "sample", "parameter", "value", "unit", "method"
    ),
    "result_list": call(compliance_samples.list_results, "sample"),
    "sample_custody": call_negative(
        sampling.record_custody,
        lambda r: r["condition"] not in ("sealed", "intact"),
        "actor",
        "sample",
        "handed_from",
        "handed_to",
        "at",
        condition="condition",
        seal_code="seal_code",
        note="note",
    ),
    "sample_custody_chain": call_negative(
        sampling.custody_chain, lambda r: not r["intact"], "sample"
    ),
    "qa_add": call_negative(
        lab_qa.record_check,
        lambda r: not r["passed"],
        "actor",
        "code",
        "plant",
        "parameter",
        "kind",
        "checked_on",
        "expected",
        "measured",
        analyst="analyst",
        note="note",
    ),
    "qa_list": call(
        lab_qa.list_checks, "plant", "kind", "parameter", failures_only="failures_only"
    ),
    "qa_summary": call_negative(
        lab_qa.qa_summary, lambda r: r["partial"] or r["failed"] > 0, "plant", "since", "until"
    ),
    "schedule_add": call(
        sampling.create_schedule,
        "actor",
        "code",
        "plant",
        "point",
        "parameter",
        "frequency_days",
        "starts_on",
    ),
    "schedule_list": call(sampling.list_schedules, "plant", "active_only"),
    "schedule_due": call_negative(sampling.schedules_due, bool, "as_of"),
    "schedule_complete": call_negative(
        sampling.complete_schedule, lambda r: r["was_overdue_days"] > 0, "actor", "code", "sample"
    ),
    "schedule_deactivate": schedule_deactivate,
    "schedule_activate": schedule_activate,
    "compliance_check": call_negative(
        compliance_samples.compliance_check,
        lambda r: not bool(r["compliant"]),
        "plant",
        since="since",
        until="until",
    ),
    "removal": call_negative(
        compliance_samples.removal_efficiency,
        lambda r: r["removal_pct"] is None,
        "plant",
        "parameter",
        on_date="on_date",
    ),
}
