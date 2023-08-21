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


def _resolve_lead(
    store: Store, lead_days: int | None, buffer_days: int
) -> tuple[int, str, dict[str, Any]]:
    if buffer_days < 0 or buffer_days > 365:
        raise invalid("buffer_days", "must be between 0 and 365")
    history = lead_time_history(store)
    if lead_days is not None:
        if lead_days < 0 or lead_days > 1825:
            raise invalid("lead_days", "must be between 0 and 1825")
        return lead_days, "caller_supplied", history
    if history["p90_lead_days"] is not None:
        return int(history["p90_lead_days"]), "p90_of_decided_renewals", history
    return DEFAULT_LEAD_DAYS, "default_no_history", history


def renewal_forecast(
    store: Store,
    as_of: str | None = None,
    *,
    lead_days: int | None = None,
    buffer_days: int = DEFAULT_BUFFER_DAYS,
    horizon_days: int = 730,
) -> dict[str, Any]:
    """Start-by worklist for every active permit and trade consent."""
    if horizon_days < 0 or horizon_days > 3650:
        raise invalid("horizon_days", "must be between 0 and 3650")
    reference = specs.as_of_day(as_of)
    lead, basis, history = _resolve_lead(store, lead_days, buffer_days)
    rows = _forecast_rows(store, reference.isoformat(), lead, buffer_days)
    within = [row for row in rows if row["days_left"] <= horizon_days]
    by_risk: dict[str, int] = {}
    for row in within:
        by_risk[row["risk"]] = by_risk.get(row["risk"], 0) + 1
    by_quarter: dict[str, int] = {}
    for row in within:
        expires = specs.parse_date(str(row["expires_on"]), "expires_on")
        quarter = f"{expires.year}-Q{(expires.month - 1) // 3 + 1}"
        by_quarter[quarter] = by_quarter.get(quarter, 0) + 1
    urgent = [r for r in within if r["risk"] in ("expired", "overdue_to_start")]
    return {
        "as_of": reference.isoformat(),
        "lead_days": lead,
        "lead_basis": basis,
        "buffer_days": buffer_days,
        "horizon_days": horizon_days,
        "history": history,
        "entries": within,
        "by_risk": by_risk,
        "expiries_by_quarter": dict(sorted(by_quarter.items())),
        "urgent": len(urgent),
        "partial": history["partial"],
    }


def renewal_worklist(
    store: Store,
    as_of: str | None = None,
    *,
    lead_days: int | None = None,
    buffer_days: int = DEFAULT_BUFFER_DAYS,
    within_days: int = 90,
) -> dict[str, Any]:
    """Only the renewals whose start-by date falls inside the window."""
    if within_days < 0 or within_days > 3650:
        raise invalid("within_days", "must be between 0 and 3650")
    forecast = renewal_forecast(
        store, as_of, lead_days=lead_days, buffer_days=buffer_days, horizon_days=3650
    )
    due = [row for row in forecast["entries"] if row["start_in_days"] <= within_days]
    not_started = [row for row in due if row["open_renewal"] is None]
    return {
        "as_of": forecast["as_of"],
        "within_days": within_days,
        "lead_days": forecast["lead_days"],
        "lead_basis": forecast["lead_basis"],
        "due": due,
        "not_started": not_started,
        "due_count": len(due),
        "not_started_count": len(not_started),
        "partial": forecast["partial"],
    }
