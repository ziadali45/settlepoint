"""Trade-effluent discharges and sampled results checked against consents.

Results with no matching consent limit are unassessed, never compliant.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs, trade
from settlepoint.errors import duplicate, invalid, invalid_transition
from settlepoint.store import Store, require_actor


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
        consent = trade.get_consent(store, consent_code)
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
    consent = trade.get_consent(store, consent_code)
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
        consent = trade.get_consent(store, consent_code)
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
    consent = trade.get_consent(store, consent_code)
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
