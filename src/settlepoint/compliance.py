"""Discharge permits, samples, lab results, and compliance evaluation."""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid, not_found
from settlepoint.plants import get_plant, get_unit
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
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM permits WHERE code = ?", (code,))
    if row is None:
        raise not_found("permit", code)
    return row


def list_permits(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.PERMIT_STATUSES, "status")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        "SELECT * FROM permits WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR status = ?) ORDER BY expires_on, code",
        (plant, plant, status, status),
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


def create_sample(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    point: str,
    sampled_at: str,
    sampler: str,
    *,
    unit_code: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    point = specs.require_choice(point, specs.SAMPLE_POINTS, "point")
    sampled = specs.parse_datetime(sampled_at, "sampled_at")
    sampler = specs.require_text(sampler, "sampler")
    with store.transaction():
        plant = get_plant(store, plant_code)
        unit = get_unit(store, unit_code) if unit_code else None
        if unit is not None and unit["plant_code"] != plant["code"]:
            raise invalid("unit", "belongs to a different plant")
        if store.exists("samples", code):
            raise duplicate("sample", code)
        store.execute(
            "INSERT INTO samples (code, plant_code, unit_code, point, sampled_at, sampler,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                unit["code"] if unit else None,
                point,
                specs.format_datetime(sampled),
                sampler,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "sample", code, f"{point}@{plant['code']}")
    return get_sample(store, code)


def get_sample(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one("SELECT * FROM samples WHERE code = ?", (code,))
    if row is None:
        raise not_found("sample", code)
    return row


def list_samples(
    store: Store,
    plant_code: str | None = None,
    point: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    if point is not None:
        point = specs.require_choice(point, specs.SAMPLE_POINTS, "point")
    if limit < 1 or limit > 10000:
        raise invalid("limit", "must be between 1 and 10000")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    return store.query_all(
        "SELECT s.*, COUNT(r.parameter) AS result_count FROM samples s"
        " LEFT JOIN lab_results r ON r.sample_code = s.code"
        " WHERE (? IS NULL OR s.plant_code = ?) AND (? IS NULL OR s.point = ?)"
        " GROUP BY s.code ORDER BY s.sampled_at DESC, s.code LIMIT ?",
        (plant, plant, point, point, limit),
    )


def add_result(
    store: Store,
    actor: str | None,
    sample_code: str,
    parameter: str,
    value: float,
    unit: str,
    method: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    parameter, unit = specs.check_parameter_unit(parameter, unit)
    value = specs.require_non_negative(value, "value")
    if parameter == "ph" and value > 14:
        raise invalid("value", "pH cannot exceed 14")
    method = method.strip()
    with store.transaction():
        sample = get_sample(store, sample_code)
        existing = store.query_one(
            "SELECT 1 AS x FROM lab_results WHERE sample_code = ? AND parameter = ?",
            (sample["code"], parameter),
        )
        if existing is not None:
            raise duplicate("lab result", f"{sample['code']}/{parameter}")
        store.execute(
            "INSERT INTO lab_results (sample_code, parameter, value, unit, method)"
            " VALUES (?, ?, ?, ?, ?)",
            (sample["code"], parameter, value, unit, method),
        )
        store.audit(
            actor, "result_add", "sample", str(sample["code"]), f"{parameter}={value} {unit}"
        )
    return {
        "sample_code": sample["code"],
        "parameter": parameter,
        "value": value,
        "unit": unit,
        "method": method,
    }


def list_results(store: Store, sample_code: str) -> list[dict[str, Any]]:
    sample = get_sample(store, sample_code)
    return store.query_all(
        "SELECT * FROM lab_results WHERE sample_code = ? ORDER BY parameter",
        (sample["code"],),
    )


def compliance_check(
    store: Store, plant_code: str, *, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Effluent results against the limits of permits active at sampling time.

    A result with no matching permit limit is reported as unassessed rather
    than silently counted as compliant.
    """
    plant = get_plant(store, plant_code)
    since_dt = specs.parse_datetime(since, "since") if since else None
    until_dt = specs.parse_datetime(until, "until") if until else None
    if since_dt and until_dt and until_dt < since_dt:
        raise invalid("until", "must not precede since")
    rows = store.query_all(
        "SELECT s.code AS sample_code, s.sampled_at, r.parameter, r.value, r.unit,"
        " p.code AS permit_code, l.limit_value, l.averaging"
        " FROM samples s"
        " JOIN lab_results r ON r.sample_code = s.code"
        " LEFT JOIN permits p ON p.plant_code = s.plant_code AND p.status = 'active'"
        "   AND date(s.sampled_at) BETWEEN p.issued_on AND p.expires_on"
        " LEFT JOIN permit_limits l ON l.permit_code = p.code"
        "   AND l.parameter = r.parameter AND l.unit = r.unit"
        " WHERE s.plant_code = ? AND s.point = 'effluent'"
        "   AND (? IS NULL OR s.sampled_at >= ?) AND (? IS NULL OR s.sampled_at <= ?)"
        " ORDER BY s.sampled_at, r.parameter",
        (
            plant["code"],
            specs.format_datetime(since_dt) if since_dt else None,
            specs.format_datetime(since_dt) if since_dt else None,
            specs.format_datetime(until_dt) if until_dt else None,
            specs.format_datetime(until_dt) if until_dt else None,
        ),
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
