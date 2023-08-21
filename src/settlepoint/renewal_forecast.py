"""Consent and permit renewal forecasting.

Expiry dates alone do not say when work must start: a permit that
expires in six months is already late if the authority historically
takes seven months to decide. This module measures decision lead
time from completed renewals (submission to decision), then works
backwards from each active permit and trade-effluent consent expiry
to a recommended start date, with a risk band that reflects whether
that date has already passed. Where no renewal history exists the
assumed lead time is stated in the output, never hidden.
"""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.store import Store

DEFAULT_LEAD_DAYS = 120
DEFAULT_BUFFER_DAYS = 30


def _percentile(values: list[int], pct: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100.0 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def lead_time_history(store: Store) -> dict[str, Any]:
    """Observed submission-to-decision durations for decided renewals."""
    rows = store.query_all(
        "SELECT code, permit_code, status, submitted_on, decision_on,"
        " CAST(julianday(decision_on) - julianday(submitted_on) AS INTEGER) AS lead_days"
        " FROM permit_renewals"
        " WHERE submitted_on IS NOT NULL AND decision_on IS NOT NULL"
        " AND status IN ('approved', 'rejected')"
        " ORDER BY decision_on, code"
    )
    leads = [int(row["lead_days"]) for row in rows if row["lead_days"] is not None]
    return {
        "decided_renewals": len(rows),
        "lead_days": leads,
        "mean_lead_days": round(sum(leads) / len(leads), 1) if leads else None,
        "median_lead_days": _percentile(leads, 50),
        "p90_lead_days": _percentile(leads, 90),
        "max_lead_days": max(leads) if leads else None,
        "approved": sum(1 for row in rows if row["status"] == "approved"),
        "rejected": sum(1 for row in rows if row["status"] == "rejected"),
        "partial": not leads,
    }


def _risk(days_left: int, start_in_days: int, has_open_renewal: bool) -> str:
    if days_left < 0:
        return "expired"
    if start_in_days < 0 and not has_open_renewal:
        return "overdue_to_start"
    if start_in_days < 0:
        return "in_progress_late"
    if start_in_days <= 30:
        return "start_soon"
    if days_left <= 365:
        return "watch"
    return "ok"


def _forecast_rows(
    store: Store, as_of: str, lead_days: int, buffer_days: int
) -> list[dict[str, Any]]:
    reference = specs.parse_date(as_of, "as_of")
    permits = store.query_all(
        "SELECT p.code, p.plant_code, p.authority AS counterparty, p.expires_on,"
        " (SELECT r.code FROM permit_renewals r WHERE r.permit_code = p.code"
        "   AND r.status IN ('draft', 'submitted') ORDER BY r.created_at LIMIT 1)"
        "   AS open_renewal,"
        " (SELECT r.status FROM permit_renewals r WHERE r.permit_code = p.code"
        "   AND r.status IN ('draft', 'submitted') ORDER BY r.created_at LIMIT 1)"
        "   AS open_renewal_status"
        " FROM permits p WHERE p.status = 'active' ORDER BY p.expires_on, p.code"
    )
    consents = store.query_all(
        "SELECT c.code, c.plant_code, cu.name AS counterparty, c.expires_on,"
        " NULL AS open_renewal, NULL AS open_renewal_status"
        " FROM trade_consents c JOIN customers cu ON cu.code = c.customer_code"
        " WHERE c.status = 'active' ORDER BY c.expires_on, c.code"
    )
    rows = []
    for kind, entries in (("permit", permits), ("trade_consent", consents)):
        for entry in entries:
            expires = specs.parse_date(str(entry["expires_on"]), "expires_on")
            days_left = (expires - reference).days
            start_by = expires - timedelta(days=lead_days + buffer_days)
            start_in = (start_by - reference).days
            rows.append(
                {
                    "kind": kind,
                    "code": entry["code"],
                    "plant_code": entry["plant_code"],
                    "counterparty": entry["counterparty"],
                    "expires_on": entry["expires_on"],
                    "days_left": days_left,
                    "start_by": start_by.isoformat(),
                    "start_in_days": start_in,
                    "open_renewal": entry["open_renewal"],
                    "open_renewal_status": entry["open_renewal_status"],
                    "risk": _risk(days_left, start_in, entry["open_renewal"] is not None),
                }
            )
    rows.sort(key=lambda r: (r["start_in_days"], r["expires_on"], r["code"]))
    return rows
