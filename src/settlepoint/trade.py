"""Trade-effluent consents: industrial discharges into the sewer.

A consent lets one customer discharge to one plant up to a maximum
daily flow and per-parameter strength limits, for a fixed term.
Discharges and sampled results are checked against those limits;
results with no matching limit are unassessed, never compliant.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.billing import get_customer
from settlepoint.errors import duplicate, invalid, invalid_transition
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor

_CONSENT_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "expired", "revoked"),
    "suspended": ("active", "expired", "revoked"),
    "expired": (),
    "revoked": (),
}


def create_consent(
    store: Store,
    actor: str | None,
    code: str,
    customer_code: str,
    plant_code: str,
    issued_on: str,
    expires_on: str,
    max_daily_flow_m3: float,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    issued = specs.parse_date(issued_on, "issued_on")
    expires = specs.parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise invalid("expires_on", "must be after issued_on")
    max_flow = specs.require_positive(max_daily_flow_m3, "max_daily_flow_m3")
    with store.transaction():
        customer = get_customer(store, customer_code)
        plant = get_plant(store, plant_code)
        if store.exists("trade_consents", code):
            raise duplicate("trade consent", code)
        store.execute(
            "INSERT INTO trade_consents (code, customer_code, plant_code, issued_on,"
            " expires_on, max_daily_flow_m3, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'active', ?)",
            (
                code,
                customer["code"],
                plant["code"],
                issued.isoformat(),
                expires.isoformat(),
                max_flow,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "trade_consent", code, f"customer={customer['code']}")
    return get_consent(store, code)


def get_consent(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("trade_consents", "trade consent", code)


def list_consents(
    store: Store,
    customer_code: str | None = None,
    plant_code: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.CONSENT_STATUSES, "status")
    customer = specs.require_code(customer_code, "customer") if customer_code else None
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        "SELECT c.*, (SELECT COUNT(*) FROM consent_limits l WHERE l.consent_code = c.code)"
        "   AS limits,"
        " (SELECT COUNT(*) FROM consent_discharges d WHERE d.consent_code = c.code)"
        "   AS discharge_days"
        " FROM trade_consents c"
        " WHERE (? IS NULL OR c.customer_code = ?) AND (? IS NULL OR c.plant_code = ?)"
        "   AND (? IS NULL OR c.status = ?)"
        " ORDER BY c.expires_on, c.code",
        (customer, customer, plant, plant, status, status),
    )


def set_consent_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.CONSENT_STATUSES, "status")
    with store.transaction():
        consent = get_consent(store, code)
        current = str(consent["status"])
        if status != current and status not in _CONSENT_TRANSITIONS[current]:
            raise invalid_transition("trade consent", current, status)
        store.execute("UPDATE trade_consents SET status = ? WHERE code = ?", (status, code))
        store.audit(actor, "status", "trade_consent", str(consent["code"]), f"{current}->{status}")
    return get_consent(store, code)


def add_consent_limit(
    store: Store,
    actor: str | None,
    consent_code: str,
    parameter: str,
    limit_value: float,
    unit: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    parameter, unit = specs.check_parameter_unit(parameter, unit)
    limit = specs.require_non_negative(limit_value, "limit_value")
    if parameter == "ph" and limit > 14:
        raise invalid("limit_value", "pH limit cannot exceed 14")
    with store.transaction():
        consent = get_consent(store, consent_code)
        existing = store.query_one(
            "SELECT 1 AS x FROM consent_limits WHERE consent_code = ? AND parameter = ?",
            (consent["code"], parameter),
        )
        if existing is not None:
            raise duplicate("consent limit", f"{consent['code']}/{parameter}")
        store.execute(
            "INSERT INTO consent_limits (consent_code, parameter, limit_value, unit)"
            " VALUES (?, ?, ?, ?)",
            (consent["code"], parameter, limit, unit),
        )
        store.audit(
            actor,
            "limit_add",
            "trade_consent",
            str(consent["code"]),
            f"{parameter}<={limit} {unit}",
        )
    return {
        "consent_code": consent["code"],
        "parameter": parameter,
        "limit_value": limit,
        "unit": unit,
    }


def list_consent_limits(store: Store, consent_code: str) -> list[dict[str, Any]]:
    consent = get_consent(store, consent_code)
    return store.query_all(
        "SELECT * FROM consent_limits WHERE consent_code = ? ORDER BY parameter", (consent["code"],)
    )


def record_discharge(
    store: Store, actor: str | None, consent_code: str, discharge_date: str, flow_m3: float
) -> dict[str, Any]:
    """Record one day's discharge; over-limit flow is flagged, not refused.

    The discharge happened whether or not it was lawful, so the record
    must land and compliance reporting carries the exceedance.
    """
    actor = require_actor(actor)
    day = specs.parse_date(discharge_date, "discharge_date")
    flow = specs.require_non_negative(flow_m3, "flow_m3")
    with store.transaction():
        consent = get_consent(store, consent_code)
        if consent["status"] != "active":
            raise invalid_transition("trade consent", str(consent["status"]), "discharging")
        if not str(consent["issued_on"]) <= day.isoformat() <= str(consent["expires_on"]):
            raise invalid("discharge_date", "outside the consent term")
        existing = store.query_one(
            "SELECT 1 AS x FROM consent_discharges WHERE consent_code = ? AND discharge_date = ?",
            (consent["code"], day.isoformat()),
        )
        if existing is not None:
            raise duplicate("consent discharge", f"{consent['code']}/{day.isoformat()}")
        store.execute(
            "INSERT INTO consent_discharges (consent_code, discharge_date, flow_m3)"
            " VALUES (?, ?, ?)",
            (consent["code"], day.isoformat(), flow),
        )
        store.audit(
            actor, "discharge", "trade_consent", str(consent["code"]), f"{day} flow_m3={flow}"
        )
    max_flow = float(consent["max_daily_flow_m3"])
    return {
        "consent_code": consent["code"],
        "discharge_date": day.isoformat(),
        "flow_m3": flow,
        "max_daily_flow_m3": max_flow,
        "over_limit": flow > max_flow,
        "utilisation_pct": round(100.0 * flow / max_flow, 2),
    }


def list_discharges(
    store: Store, consent_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    consent = get_consent(store, consent_code)
    return store.query_all(
        "SELECT d.*, c.max_daily_flow_m3,"
        " (d.flow_m3 > c.max_daily_flow_m3) AS over_limit,"
        " (SELECT COUNT(*) FROM consent_results r"
        "   WHERE r.consent_code = d.consent_code"
        "     AND r.discharge_date = d.discharge_date) AS results"
        " FROM consent_discharges d JOIN trade_consents c ON c.code = d.consent_code"
        " WHERE d.consent_code = ?"
        "   AND (? IS NULL OR d.discharge_date >= ?) AND (? IS NULL OR d.discharge_date <= ?)"
        " ORDER BY d.discharge_date",
        (consent["code"], *specs.optional_date_range(since, until)),
    )


def add_discharge_result(
    store: Store,
    actor: str | None,
    consent_code: str,
    discharge_date: str,
    parameter: str,
    value: float,
    unit: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(discharge_date, "discharge_date")
    parameter, unit = specs.check_parameter_unit(parameter, unit)
    value = specs.require_non_negative(value, "value")
    if parameter == "ph" and value > 14:
        raise invalid("value", "pH cannot exceed 14")
    with store.transaction():
        consent = get_consent(store, consent_code)
        discharge = store.query_one(
            "SELECT 1 AS x FROM consent_discharges WHERE consent_code = ? AND discharge_date = ?",
            (consent["code"], day.isoformat()),
        )
        if discharge is None:
            raise invalid("discharge_date", "no discharge recorded that day")
        existing = store.query_one(
            "SELECT 1 AS x FROM consent_results WHERE consent_code = ?"
            " AND discharge_date = ? AND parameter = ?",
            (consent["code"], day.isoformat(), parameter),
        )
        if existing is not None:
            raise duplicate("consent result", f"{consent['code']}/{day}/{parameter}")
        store.execute(
            "INSERT INTO consent_results (consent_code, discharge_date, parameter, value, unit)"
            " VALUES (?, ?, ?, ?, ?)",
            (consent["code"], day.isoformat(), parameter, value, unit),
        )
        store.audit(
            actor,
            "result_add",
            "trade_consent",
            str(consent["code"]),
            f"{parameter}={value} {unit}",
        )
    return {
        "consent_code": consent["code"],
        "discharge_date": day.isoformat(),
        "parameter": parameter,
        "value": value,
        "unit": unit,
    }


def consent_compliance(
    store: Store, consent_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Flow and strength exceedances for one consent over a period."""
    consent = get_consent(store, consent_code)
    params = (consent["code"], *specs.optional_date_range(since, until))
    flow_rows = store.query_all(
        "SELECT discharge_date, flow_m3 FROM consent_discharges WHERE consent_code = ?"
        " AND (? IS NULL OR discharge_date >= ?) AND (? IS NULL OR discharge_date <= ?)"
        " ORDER BY discharge_date",
        params,
    )
    result_rows = store.query_all(
        "SELECT r.discharge_date, r.parameter, r.value, r.unit, l.limit_value"
        " FROM consent_results r"
        " LEFT JOIN consent_limits l ON l.consent_code = r.consent_code"
        "   AND l.parameter = r.parameter AND l.unit = r.unit"
        " WHERE r.consent_code = ?"
        "   AND (? IS NULL OR r.discharge_date >= ?) AND (? IS NULL OR r.discharge_date <= ?)"
        " ORDER BY r.discharge_date, r.parameter",
        params,
    )
    max_flow = float(consent["max_daily_flow_m3"])
    flow_violations = [
        {**row, "max_daily_flow_m3": max_flow, "exceedance_m3": round(row["flow_m3"] - max_flow, 3)}
        for row in flow_rows
        if float(row["flow_m3"]) > max_flow
    ]
    violations: list[dict[str, Any]] = []
    unassessed: list[dict[str, Any]] = []
    for row in result_rows:
        if row["limit_value"] is None:
            unassessed.append(row)
        elif float(row["value"]) > float(row["limit_value"]):
            entry = dict(row)
            entry["exceedance"] = round(float(row["value"]) - float(row["limit_value"]), 6)
            violations.append(entry)
    assessed = len(result_rows) - len(unassessed)
    return {
        "consent_code": consent["code"],
        "customer_code": consent["customer_code"],
        "status": consent["status"],
        "discharge_days": len(flow_rows),
        "total_flow_m3": round(sum(float(row["flow_m3"]) for row in flow_rows), 3),
        "flow_violations": flow_violations,
        "flow_violation_count": len(flow_violations),
        "assessed_results": assessed,
        "violations": violations,
        "violation_count": len(violations),
        "unassessed": unassessed,
        "unassessed_count": len(unassessed),
        "compliant": not flow_violations and not violations and not unassessed,
    }
