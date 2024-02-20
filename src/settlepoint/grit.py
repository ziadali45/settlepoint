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
from settlepoint.errors import conflict, duplicate, invalid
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


def record_reading(
    store: Store,
    actor: str | None,
    unit_code: str,
    read_on: str,
    flow_m3d: float,
    grit_captured_kg: float,
    volatile_pct: float,
    *,
    washwater_m3: float = 0.0,
    run_hours: float = 0.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    flow = specs.require_non_negative(flow_m3d, "flow_m3d")
    captured = specs.require_non_negative(grit_captured_kg, "grit_captured_kg")
    volatile = specs.require_non_negative(volatile_pct, "volatile_pct")
    if volatile > 100.0:
        raise invalid("volatile_pct", "must be between 0 and 100")
    washwater = specs.require_non_negative(washwater_m3, "washwater_m3")
    hours = specs.require_non_negative(run_hours, "run_hours")
    if hours > 24.0:
        raise invalid("run_hours", "must be between 0 and 24")
    if flow == 0 and captured > 0:
        raise invalid("grit_captured_kg", "grit cannot be captured with no flow")
    with store.transaction():
        unit = store.fetch_code("grit_units", "grit unit", unit_code)
        if unit["status"] in ("maintenance", "out_of_service"):
            raise conflict(f"a {unit['status']} grit unit cannot record flow")
        existing = store.query_one(
            "SELECT 1 AS x FROM grit_readings WHERE unit_code = ? AND read_on = ?",
            (unit["code"], day),
        )
        if existing is not None:
            raise duplicate("grit reading", f"{unit['code']}/{day}")
        store.execute(
            "INSERT INTO grit_readings (unit_code, read_on, flow_m3d,"
            " grit_captured_kg, volatile_pct, washwater_m3, run_hours,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                unit["code"],
                day,
                flow,
                captured,
                volatile,
                washwater,
                hours,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "record", "grit_unit", str(unit["code"]), day)
    row = {
        "unit_code": unit["code"],
        "read_on": day,
        "flow_m3d": flow,
        "grit_captured_kg": captured,
        "volatile_pct": volatile,
        "washwater_m3": washwater,
        "run_hours": hours,
    }
    return {**row, **_verdict(unit, row)}


def list_readings(
    store: Store, unit_code: str, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    unit = store.fetch_code("grit_units", "grit unit", unit_code)
    rows = store.query_all(
        "SELECT * FROM grit_readings WHERE unit_code = ?"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY read_on DESC",
        (unit["code"], *specs.optional_date_range(since, until)),
    )
    return [{**row, **_verdict(unit, row)} for row in rows]


def record_removal(
    store: Store,
    actor: str | None,
    code: str,
    unit_code: str,
    removed_on: str,
    wet_tonnes: float,
    *,
    disposal_route: str = "",
    cost: str = "0",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(removed_on, "removed_on").isoformat()
    tonnes = specs.require_positive(wet_tonnes, "wet_tonnes")
    cost_cents = specs.parse_money_cents(cost, "cost")
    with store.transaction():
        unit = store.fetch_code("grit_units", "grit unit", unit_code)
        if store.exists("grit_removals", code):
            raise duplicate("grit removal", code)
        store.execute(
            "INSERT INTO grit_removals (code, unit_code, removed_on,"
            " wet_tonnes, disposal_route, cost_cents, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                unit["code"],
                day,
                tonnes,
                disposal_route.strip(),
                cost_cents,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "removal", "grit_unit", str(unit["code"]), code)
    return _removal_row(store.fetch_code("grit_removals", "grit removal", code))


def _removal_row(row: dict[str, Any]) -> dict[str, Any]:
    tonnes = float(row["wet_tonnes"])
    return {
        **row,
        "cost": specs.format_money(int(row["cost_cents"])),
        "cost_per_tonne": specs.format_money(round(int(row["cost_cents"]) / tonnes)),
    }


def list_removals(store: Store, unit_code: str | None = None) -> list[dict[str, Any]]:
    unit = specs.optional_code(unit_code, "unit")
    rows = store.query_all(
        "SELECT * FROM grit_removals WHERE (? IS NULL OR unit_code = ?)"
        " ORDER BY removed_on DESC, code",
        (unit, unit),
    )
    return [_removal_row(row) for row in rows]


def unit_summary(
    store: Store, unit_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Capture, washing quality and removals over a period.

    Capture and volatile share are weighted by flow and captured
    mass respectively, so one storm day cannot be averaged away
    by quiet days either side of it.
    """
    unit = get_unit(store, unit_code)
    days = list_readings(store, str(unit["code"]), since, until)
    start, _, end, _ = specs.optional_date_range(since, until)
    removals = [
        removal
        for removal in list_removals(store, str(unit["code"]))
        if (start is None or str(removal["removed_on"]) >= start)
        and (end is None or str(removal["removed_on"]) <= end)
    ]
    flow = ranking.total(days, "flow_m3d", 1)
    captured = ranking.total(days, "grit_captured_kg", 2)
    capture = round(captured * 1000.0 / flow, 3) if flow else None
    organic = ranking.total(days, "organic_kg", 2)
    return {
        "unit_code": unit["code"],
        "plant_code": unit["plant_code"],
        "kind": unit["kind"],
        "status": unit["status"],
        "days": len(days),
        "flow_m3": flow,
        "grit_captured_kg": captured,
        "capture_kg_per_ml": capture,
        "benchmark_capture_kg_per_ml": BENCHMARK_CAPTURE_KG_PER_ML,
        "capture_vs_benchmark_pct": (
            ranking.pct(capture, BENCHMARK_CAPTURE_KG_PER_ML) if capture is not None else None
        ),
        "mean_volatile_pct": ranking.mean(ranking.field_values(days, "volatile_pct"), 2),
        "captured_weighted_volatile_pct": ranking.pct(organic, captured, 2),
        "poorly_washed_days": ranking.problem_days(days, "poorly_washed"),
        "capture_below_benchmark_days": ranking.problem_days(days, "capture_below_benchmark"),
        "flow_above_design_days": ranking.problem_days(days, "flow_above_design"),
        "washwater_m3": ranking.total(days, "washwater_m3", 2),
        "mean_run_hours": ranking.mean(ranking.field_values(days, "run_hours"), 2),
        "removals": len(removals),
        "removed_wet_tonnes": ranking.total(removals, "wet_tonnes", 3),
        "removal_cost": specs.format_money(sum(int(item["cost_cents"]) for item in removals)),
        "partial": not days,
    }


def grit_trend(store: Store, unit_code: str) -> dict[str, Any]:
    """Monthly capture rate and volatile share for one unit."""
    unit = get_unit(store, unit_code)
    months: list[dict[str, Any]] = []
    for month, days in ranking.monthly_groups(list_readings(store, str(unit["code"]))):
        flow = ranking.total(days, "flow_m3d", 1)
        captured = ranking.total(days, "grit_captured_kg", 2)
        months.append(
            {
                "month": month,
                "days": len(days),
                "flow_m3": flow,
                "grit_captured_kg": captured,
                "capture_kg_per_ml": round(captured * 1000.0 / flow, 3) if flow else None,
                "mean_volatile_pct": ranking.mean(ranking.field_values(days, "volatile_pct"), 2),
                "poorly_washed_days": len(ranking.problem_days(days, "poorly_washed")),
            }
        )
    measured = [item for item in months if item["capture_kg_per_ml"] is not None]
    best = max(measured, key=lambda item: item["capture_kg_per_ml"] or 0.0, default=None)
    return {
        "unit_code": unit["code"],
        "months": months,
        "best_capture_month": best["month"] if best else None,
        "partial": not months,
    }


def compare_units(store: Store, plant_code: str) -> dict[str, Any]:
    """Rank a plant's grit units by flow-weighted capture rate."""
    plant = plants.get_plant(store, plant_code)
    summaries = [
        unit_summary(store, str(unit["code"])) for unit in list_units(store, str(plant["code"]))
    ]
    ranked = ranking.rank_summaries(summaries, "capture_kg_per_ml")
    measured = bool(ranked) and ranked[0]["capture_kg_per_ml"] is not None
    return {
        "plant_code": plant["code"],
        "units": ranked,
        "best_capture": ranked[0]["unit_code"] if measured else None,
        "partial": not ranked or any(summary["partial"] for summary in ranked),
    }


def capacity_check(store: Store, plant_code: str, peak_flow_m3d: float) -> dict[str, Any]:
    """Primary grit capacity against peak flow.

    Only aerated channels, vortex units and detritors see the full
    flow; classifiers and washers treat the grit stream and are
    named as excluded rather than double-counted in series.
    """
    peak = specs.require_non_negative(peak_flow_m3d, "peak_flow_m3d")
    plant = plants.get_plant(store, plant_code)
    in_service = [
        unit for unit in list_units(store, str(plant["code"])) if unit["status"] == "in_service"
    ]
    counted = [unit for unit in in_service if unit["kind"] in PRIMARY_KINDS]
    capacity = sum(float(unit["design_flow_m3d"]) for unit in counted)
    return {
        "plant_code": plant["code"],
        "counted_units": [unit["code"] for unit in counted],
        "excluded_units": [
            unit["code"] for unit in in_service if unit["kind"] not in PRIMARY_KINDS
        ],
        "design_capacity_m3d": round(capacity, 1),
        "peak_flow_m3d": peak,
        "headroom_m3d": round(capacity - peak, 1),
        "utilisation_pct": ranking.pct(peak, capacity),
        "covers_peak": capacity >= peak,
        "partial": not counted,
    }
