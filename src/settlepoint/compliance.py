"""Discharge permits, samples, lab results, and compliance evaluation."""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.compliance_samples import add_result as add_result
from settlepoint.compliance_samples import create_sample as create_sample
from settlepoint.compliance_samples import get_sample as get_sample
from settlepoint.compliance_samples import list_results as list_results
from settlepoint.compliance_samples import list_samples as list_samples
from settlepoint.errors import duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor


def create_permit(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    authority: str,
    issued_on: str,
    expires_on: str,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    authority = specs.require_text(authority, "authority")
    issued = specs.parse_date(issued_on, "issued_on")
    expires = specs.parse_date(expires_on, "expires_on")
    if expires <= issued:
        raise invalid("expires_on", "must be after issued_on")
    with store.transaction():
        plant = get_plant(store, plant_code)
        if store.exists("permits", code):
            raise duplicate("permit", code)
        store.execute(
            "INSERT INTO permits (code, plant_code, authority, issued_on, expires_on,"
            " status, created_at) VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (
                code,
                plant["code"],
                authority,
                issued.isoformat(),
                expires.isoformat(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "permit", code, f"plant={plant['code']}")
    return get_permit(store, code)


def get_permit(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("permits", "permit", code)


def list_permits(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    return store.list_plant_status(
        "permits", "expires_on, code", plant_code, status, specs.PERMIT_STATUSES
    )


def set_permit_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.PERMIT_STATUSES, "status")
    with store.transaction():
        permit = get_permit(store, code)
        store.execute("UPDATE permits SET status = ? WHERE code = ?", (status, permit["code"]))
        store.audit(actor, "status", "permit", str(permit["code"]), f"{permit['status']}->{status}")
    return get_permit(store, code)


def add_permit_limit(
    store: Store,
    actor: str | None,
    permit_code: str,
    parameter: str,
    limit_value: float,
    unit: str,
    averaging: str = "daily",
) -> dict[str, Any]:
    actor = require_actor(actor)
    parameter, unit = specs.check_parameter_unit(parameter, unit)
    limit = specs.require_non_negative(limit_value, "limit_value")
    averaging = specs.require_choice(averaging, specs.AVERAGING_PERIODS, "averaging")
    if parameter == "ph" and limit > 14:
        raise invalid("limit_value", "pH limit cannot exceed 14")
    with store.transaction():
        permit = get_permit(store, permit_code)
        existing = store.query_one(
            "SELECT 1 AS x FROM permit_limits WHERE permit_code = ?"
            " AND parameter = ? AND averaging = ?",
            (permit["code"], parameter, averaging),
        )
        if existing is not None:
            raise duplicate("permit limit", f"{permit['code']}/{parameter}/{averaging}")
        store.execute(
            "INSERT INTO permit_limits (permit_code, parameter, limit_value, unit, averaging)"
            " VALUES (?, ?, ?, ?, ?)",
            (permit["code"], parameter, limit, unit, averaging),
        )
        store.audit(
            actor, "limit_add", "permit", str(permit["code"]), f"{parameter}<={limit} {unit}"
        )
    return {
        "permit_code": permit["code"],
        "parameter": parameter,
        "limit_value": limit,
        "unit": unit,
        "averaging": averaging,
    }


def list_permit_limits(store: Store, permit_code: str) -> list[dict[str, Any]]:
    permit = get_permit(store, permit_code)
    return store.query_all(
        "SELECT * FROM permit_limits WHERE permit_code = ? ORDER BY parameter, averaging",
        (permit["code"],),
    )


def compliance_check(
    store: Store, plant_code: str, *, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Effluent results against the limits of permits active at sampling time.

    A result with no matching permit limit is reported as unassessed rather
    than silently counted as compliant.
    """
    plant = get_plant(store, plant_code)
    # Overlapping active permits can match one result several times;
    # the window keeps only the most stringent (lowest) limit per
    # result, with unassessed (NULL limit) rows ranked last, so the
    # dedupe happens in SQL rather than over rows pulled to Python.
    rows = store.query_all(
        "WITH matched AS ("
        " SELECT s.code AS sample_code, s.sampled_at, r.parameter, r.value, r.unit,"
        " p.code AS permit_code, l.limit_value, l.averaging,"
        " ROW_NUMBER() OVER ("
        "   PARTITION BY s.code, r.parameter"
        "   ORDER BY l.limit_value IS NULL, l.limit_value, p.code"
        " ) AS governing"
        " FROM samples s"
        " JOIN lab_results r ON r.sample_code = s.code"
        " LEFT JOIN permits p ON p.plant_code = s.plant_code AND p.status = 'active'"
        "   AND date(s.sampled_at) BETWEEN p.issued_on AND p.expires_on"
        " LEFT JOIN permit_limits l ON l.permit_code = p.code"
        "   AND l.parameter = r.parameter AND l.unit = r.unit"
        " WHERE s.plant_code = ? AND s.point = 'effluent'"
        "   AND (? IS NULL OR s.sampled_at >= ?) AND (? IS NULL OR s.sampled_at <= ?)"
        ") SELECT sample_code, sampled_at, parameter, value, unit,"
        " permit_code, limit_value, averaging FROM matched WHERE governing = 1"
        " ORDER BY sampled_at, parameter",
        (plant["code"], *specs.optional_datetime_range(since, until)),
    )
    violations: list[dict[str, Any]] = []
    unassessed: list[dict[str, Any]] = []
    assessed = 0
    for row in rows:
        if row["limit_value"] is None:
            unassessed.append(row)
            continue
        assessed += 1
        if float(row["value"]) > float(row["limit_value"]):
            entry = dict(row)
            entry["exceedance"] = round(float(row["value"]) - float(row["limit_value"]), 6)
            entry["exceedance_pct"] = (
                round(100.0 * entry["exceedance"] / float(row["limit_value"]), 2)
                if float(row["limit_value"]) > 0
                else None
            )
            violations.append(entry)
    return {
        "plant_code": plant["code"],
        "assessed": assessed,
        "violations": violations,
        "violation_count": len(violations),
        "unassessed": unassessed,
        "unassessed_count": len(unassessed),
        "compliant": not violations and not unassessed,
    }


def removal_efficiency(
    store: Store, plant_code: str, parameter: str, *, on_date: str | None = None
) -> dict[str, Any]:
    """Mean influent vs effluent concentration and percentage removed."""
    plant = get_plant(store, plant_code)
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    day = specs.parse_date(on_date, "on_date") if on_date else None
    rows = store.query_all(
        "SELECT s.point, AVG(r.value) AS mean_value, COUNT(*) AS n"
        " FROM samples s JOIN lab_results r ON r.sample_code = s.code"
        " WHERE s.plant_code = ? AND r.parameter = ?"
        "   AND s.point IN ('influent', 'effluent')"
        "   AND (? IS NULL OR date(s.sampled_at) = ?)"
        " GROUP BY s.point",
        (
            plant["code"],
            parameter,
            day.isoformat() if day else None,
            day.isoformat() if day else None,
        ),
    )
    means = {str(r["point"]): (float(r["mean_value"]), int(r["n"])) for r in rows}
    influent = means.get("influent", (None, 0))
    effluent = means.get("effluent", (None, 0))
    removal = None
    if influent[0] is not None and effluent[0] is not None and influent[0] > 0:
        removal = round(100.0 * (influent[0] - effluent[0]) / influent[0], 2)
    return {
        "plant_code": plant["code"],
        "parameter": parameter,
        "influent_mean": influent[0],
        "influent_count": influent[1],
        "effluent_mean": effluent[0],
        "effluent_count": effluent[1],
        "removal_pct": removal,
    }
