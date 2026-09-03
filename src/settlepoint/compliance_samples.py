"""Samples, lab results, and compliance evaluation against permit limits."""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid
from settlepoint.plants import get_plant, get_unit
from settlepoint.store import Store, require_actor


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
    return store.fetch_code("samples", "sample", code)


def list_samples(
    store: Store, plant_code: str | None = None, point: str | None = None, limit: int = 100
) -> list[dict[str, Any]]:
    point = specs.optional_choice(point, specs.SAMPLE_POINTS, "point")
    if limit < 1 or limit > 10000:
        raise invalid("limit", "must be between 1 and 10000")
    plant = specs.optional_code(plant_code, "plant")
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
        "SELECT * FROM lab_results WHERE sample_code = ? ORDER BY parameter", (sample["code"],)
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
