"""Grit channel, classifier and washer performance.

Grit that passes the inlet works wears pumps and fills digesters,
while grit washed badly carries organics to disposal and smells.
Each unit therefore records flow, grit captured and the volatile
(organic) share of that grit: past the stated 15% volatile limit
the grit is poorly washed, whatever the tonnage says. Capture is
judged per megalitre treated against a stated benchmark, so a
quiet day and a storm day are comparable. This is the asset and
its performance; disposal loads by kind stay in ``screenings``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor

GRIT_KINDS = ("aerated_channel", "vortex", "detritor", "classifier", "washer")
GRIT_STATUSES = ("in_service", "standby", "maintenance", "out_of_service")
# Primary removal units see the full flow; classifiers and washers
# treat the grit stream, so only these count toward hydraulics.
PRIMARY_KINDS = ("aerated_channel", "vortex", "detritor")
VOLATILE_LIMIT_PCT = 15.0
BENCHMARK_CAPTURE_KG_PER_ML = 20.0
WASHWATER_LIMIT_PCT = 5.0
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("standby", "maintenance", "out_of_service"),
    "standby": ("in_service", "maintenance", "out_of_service"),
    "maintenance": ("standby", "out_of_service"),
    "out_of_service": ("standby",),
}


def create_unit(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    design_flow_m3d: float,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, GRIT_KINDS, "kind")
    design = specs.require_positive(design_flow_m3d, "design_flow_m3d")
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("grit_units", code):
            raise duplicate("grit unit", code)
        store.execute(
            "INSERT INTO grit_units (code, plant_code, name, kind,"
            " design_flow_m3d, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'in_service', ?)",
            (code, plant["code"], name, kind, design, specs.format_datetime(specs.now_utc())),
        )
        store.audit(actor, "create", "grit_unit", code, str(plant["code"]))
    return get_unit(store, code)


def _verdict(unit: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    flow = float(row["flow_m3d"])
    captured = float(row["grit_captured_kg"])
    volatile = float(row["volatile_pct"])
    capture = round(captured * 1000.0 / flow, 3) if flow else None
    problems: list[str] = []
    if volatile > VOLATILE_LIMIT_PCT:
        problems.append("poorly_washed")
    if capture is not None and capture < BENCHMARK_CAPTURE_KG_PER_ML:
        problems.append("capture_below_benchmark")
    if flow > float(unit["design_flow_m3d"]):
        problems.append("flow_above_design")
    if flow > 0 and float(row["run_hours"]) == 0:
        problems.append("unit_not_running")
    washwater_pct = ranking.pct(float(row["washwater_m3"]), flow)
    if washwater_pct is not None and washwater_pct > WASHWATER_LIMIT_PCT:
        problems.append("excess_washwater")
    return {
        "capture_kg_per_ml": capture,
        "benchmark_capture_kg_per_ml": BENCHMARK_CAPTURE_KG_PER_ML,
        "capture_vs_benchmark_pct": (
            ranking.pct(capture, BENCHMARK_CAPTURE_KG_PER_ML) if capture is not None else None
        ),
        "wash_quality": "poorly_washed" if volatile > VOLATILE_LIMIT_PCT else "well_washed",
        "organic_kg": round(captured * volatile / 100.0, 2),
        "inert_kg": round(captured * (100.0 - volatile) / 100.0, 2),
        "washwater_pct_of_flow": washwater_pct,
        "flow_vs_design_pct": ranking.pct(flow, float(unit["design_flow_m3d"])),
        "problems": problems,
        "performing": not problems,
    }


def get_unit(store: Store, code: str) -> dict[str, Any]:
    unit = store.fetch_code("grit_units", "grit unit", code)
    latest = store.query_one(
        "SELECT * FROM grit_readings WHERE unit_code = ? ORDER BY read_on DESC LIMIT 1",
        (unit["code"],),
    )
    verdict = _verdict(unit, latest) if latest else None
    return {
        **unit,
        "latest_read_on": latest["read_on"] if latest else None,
        "latest_capture_kg_per_ml": verdict["capture_kg_per_ml"] if verdict else None,
        "latest_volatile_pct": latest["volatile_pct"] if latest else None,
        "latest_wash_quality": verdict["wash_quality"] if verdict else None,
    }


def list_units(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "grit_units", "plant_code, code", plant_code, status, GRIT_STATUSES
    )
    return [get_unit(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, GRIT_STATUSES, "status")
    with store.transaction():
        unit = store.fetch_code("grit_units", "grit unit", code)
        specs.require_transition("grit unit", TRANSITIONS, str(unit["status"]), target)
        store.execute("UPDATE grit_units SET status = ? WHERE code = ?", (target, unit["code"]))
        store.audit(actor, "status", "grit_unit", str(unit["code"]), target)
    return get_unit(store, str(unit["code"]))
