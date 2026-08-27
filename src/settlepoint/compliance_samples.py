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
