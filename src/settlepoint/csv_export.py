"""CSV exports of operational datasets for spreadsheets and regulators.

Each dataset is a fixed, literal query with bound filter parameters;
the dataset name selects from a closed registry, never from caller
SQL. Files are written ``0600`` like other exports, with a header row
and ISO dates, so they open cleanly in any spreadsheet.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.store import Store


def _plant_day(table: str, columns: tuple[str, ...]) -> tuple[tuple[str, ...], str]:
    """Dataset over one plant-day table, filtered by plant and date.

    Table and column names are registry literals defined in this
    module, never caller input; filter values stay bound.
    """
    selected = ", ".join(columns)
    return columns, (
        f"SELECT {selected} FROM {table}"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR read_on >= ?) AND (? IS NULL OR read_on <= ?)"
        " ORDER BY plant_code, read_on"
    )


def _asset_day(
    readings: str, assets: str, foreign_key: str, columns: tuple[str, ...]
) -> tuple[tuple[str, ...], str]:
    """Dataset over asset daily readings joined to their plant.

    ``columns`` are reading columns; plant_code and the asset
    code lead the export. Names are registry literals only.
    """
    selected = ", ".join(
        ["a.plant_code", f"r.{foreign_key}"] + [f"r.{column}" for column in columns]
    )
    return ("plant_code", foreign_key, *columns), (
        f"SELECT {selected} FROM {readings} r"
        f" JOIN {assets} a ON a.code = r.{foreign_key}"
        " WHERE (? IS NULL OR a.plant_code = ?)"
        " AND (? IS NULL OR r.read_on >= ?) AND (? IS NULL OR r.read_on <= ?)"
        f" ORDER BY r.read_on, r.{foreign_key}"
    )


# dataset -> (columns, query with plant/since/until nullable parameters)
_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "flow": (
        ("plant_code", "reading_date", "flow_m3", "rainfall_mm"),
        "SELECT plant_code, reading_date, flow_m3, rainfall_mm FROM flow_readings"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR reading_date >= ?) AND (? IS NULL OR reading_date <= ?)"
        " ORDER BY plant_code, reading_date",
    ),
    "lab_results": (
        ("plant_code", "sample_code", "point", "sampled_at", "parameter", "value", "unit"),
        "SELECT s.plant_code, s.code AS sample_code, s.point, s.sampled_at,"
        " r.parameter, r.value, r.unit"
        " FROM samples s JOIN lab_results r ON r.sample_code = s.code"
        " WHERE (? IS NULL OR s.plant_code = ?)"
        " AND (? IS NULL OR date(s.sampled_at) >= ?) AND (? IS NULL OR date(s.sampled_at) <= ?)"
        " ORDER BY s.sampled_at, s.code, r.parameter",
    ),
    "sludge": (
        (
            "plant_code",
            "code",
            "produced_on",
            "wet_tonnes",
            "dry_solids_pct",
            "dry_tonnes",
            "status",
            "disposal_route",
            "disposed_on",
            "cost_cents",
        ),
        "SELECT plant_code, code, produced_on, wet_tonnes, dry_solids_pct,"
        " ROUND(wet_tonnes * dry_solids_pct / 100.0, 3) AS dry_tonnes,"
        " status, disposal_route, disposed_on, cost_cents FROM sludge_batches"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR produced_on >= ?) AND (? IS NULL OR produced_on <= ?)"
        " ORDER BY produced_on, code",
    ),
    "energy": (
        ("plant_code", "meter_code", "kind", "reading_date", "consumption", "unit", "cost_cents"),
        "SELECT m.plant_code, m.code AS meter_code, m.kind, r.reading_date,"
        " r.consumption, m.unit, r.cost_cents"
        " FROM energy_readings r JOIN energy_meters m ON m.code = r.meter_code"
        " WHERE (? IS NULL OR m.plant_code = ?)"
        " AND (? IS NULL OR r.reading_date >= ?) AND (? IS NULL OR r.reading_date <= ?)"
        " ORDER BY r.reading_date, m.code",
    ),
    "overflows": (
        (
            "plant_code",
            "catchment_code",
            "code",
            "started_at",
            "ended_at",
            "estimated_volume_m3",
            "cause",
            "status",
        ),
        "SELECT c.plant_code, o.catchment_code, o.code, o.started_at, o.ended_at,"
        " o.estimated_volume_m3, o.cause, o.status"
        " FROM overflow_events o JOIN catchments c ON c.code = o.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR date(o.started_at) >= ?) AND (? IS NULL OR date(o.started_at) <= ?)"
        " ORDER BY o.started_at, o.code",
    ),
    "nutrients": _plant_day(
        "nutrient_readings",
        (
            "plant_code",
            "read_on",
            "flow_m3d",
            "influent_tn_mg_l",
            "effluent_tn_mg_l",
            "influent_tp_mg_l",
            "effluent_tp_mg_l",
            "effluent_ammonia_mg_l",
        ),
    ),
    "sludge_age": _plant_day(
        "sludge_age_readings",
        (
            "plant_code",
            "read_on",
            "basin_volume_m3",
            "mlss_mg_l",
            "mlvss_mg_l",
            "waste_flow_m3d",
            "effluent_flow_m3d",
            "svi_ml_g",
        ),
    ),
    "clarifiers": _asset_day(
        "clarifier_readings",
        "clarifiers",
        "clarifier_code",
        (
            "read_on",
            "flow_m3d",
            "ras_flow_m3d",
            "mlss_mg_l",
            "blanket_depth_m",
            "effluent_tss_mg_l",
        ),
    ),
    "filters": _asset_day(
        "tertiary_filter_readings",
        "tertiary_filters",
        "filter_code",
        (
            "read_on",
            "flow_m3d",
            "influent_tss_mg_l",
            "effluent_tss_mg_l",
            "headloss_m",
            "turbidity_ntu",
        ),
    ),
    "primary": _asset_day(
        "primary_tank_readings",
        "primary_tanks",
        "tank_code",
        (
            "read_on",
            "flow_m3d",
            "influent_tss_mg_l",
            "effluent_tss_mg_l",
            "sludge_withdrawn_m3",
            "sludge_solids_pct",
        ),
    ),
    "thickeners": _asset_day(
        "thickener_readings",
        "thickeners",
        "thickener_code",
        (
            "read_on",
            "feed_flow_m3d",
            "feed_solids_pct",
            "thickened_flow_m3d",
            "thickened_solids_pct",
            "polymer_kg",
        ),
    ),
    "grit": _asset_day(
        "grit_readings",
        "grit_units",
        "unit_code",
        ("read_on", "flow_m3d", "grit_captured_kg", "volatile_pct", "washwater_m3", "run_hours"),
    ),
    "lab_sla": (
        (
            "plant_code",
            "code",
            "parameter",
            "priority",
            "received_at",
            "due_at",
            "reported_at",
            "status",
        ),
        "SELECT plant_code, code, parameter, priority, received_at, due_at,"
        " reported_at, status FROM lab_jobs"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR date(received_at) >= ?)"
        " AND (? IS NULL OR date(received_at) <= ?)"
        " ORDER BY received_at, code",
    ),
    "return_liquors": _plant_day(
        "return_liquor_readings",
        (
            "plant_code",
            "read_on",
            "centrate_flow_m3d",
            "centrate_ammonia_mg_l",
            "supernatant_flow_m3d",
            "supernatant_ammonia_mg_l",
            "influent_flow_m3d",
            "influent_ammonia_mg_l",
        ),
    ),
    "membrane": _asset_day(
        "membrane_readings",
        "membrane_trains",
        "train_code",
        ("read_on", "permeate_m3", "feed_m3", "tmp_kpa", "temperature_c", "turbidity_ntu"),
    ),
    "storm_events": (
        (
            "plant_code",
            "tank_code",
            "code",
            "kind",
            "started_at",
            "ended_at",
            "volume_m3",
            "rainfall_mm",
        ),
        "SELECT t.plant_code, e.tank_code, e.code, e.kind, e.started_at,"
        " e.ended_at, e.volume_m3, e.rainfall_mm FROM storm_tank_events e"
        " JOIN storm_tanks t ON t.code = e.tank_code"
        " WHERE (? IS NULL OR t.plant_code = ?)"
        " AND (? IS NULL OR date(e.started_at) >= ?)"
        " AND (? IS NULL OR date(e.started_at) <= ?)"
        " ORDER BY e.started_at, e.code",
    ),
    "flow_meter_checks": (
        (
            "plant_code",
            "meter_code",
            "code",
            "checked_on",
            "check_kind",
            "reference_m3h",
            "meter_m3h",
            "result",
        ),
        "SELECT m.plant_code, c.meter_code, c.code, c.checked_on, c.check_kind,"
        " c.reference_m3h, c.meter_m3h, c.result FROM flow_meter_checks c"
        " JOIN flow_meters m ON m.code = c.meter_code"
        " WHERE (? IS NULL OR m.plant_code = ?)"
        " AND (? IS NULL OR c.checked_on >= ?) AND (? IS NULL OR c.checked_on <= ?)"
        " ORDER BY c.checked_on, c.code",
    ),
    "fog_services": (
        (
            "plant_code",
            "trap_code",
            "code",
            "serviced_on",
            "volume_removed_litres",
            "contractor",
            "disposal_route",
            "cost_cents",
        ),
        "SELECT t.plant_code, s.trap_code, s.code, s.serviced_on,"
        " s.volume_removed_litres, s.contractor, s.disposal_route, s.cost_cents"
        " FROM fog_services s JOIN grease_traps t ON t.code = s.trap_code"
        " WHERE (? IS NULL OR t.plant_code = ?)"
        " AND (? IS NULL OR s.serviced_on >= ?) AND (? IS NULL OR s.serviced_on <= ?)"
        " ORDER BY s.serviced_on, s.code",
    ),
    "lining": (
        (
            "plant_code",
            "project_code",
            "code",
            "pipe_code",
            "method",
            "length_m",
            "installed_on",
            "status",
        ),
        "SELECT p.plant_code, r.project_code, r.code, r.pipe_code, r.method,"
        " r.length_m, r.installed_on, r.status FROM lining_runs r"
        " JOIN lining_projects p ON p.code = r.project_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR r.installed_on >= ?)"
        " AND (? IS NULL OR r.installed_on <= ?)"
        " ORDER BY r.installed_on, r.code",
    ),
    "chlorination": _plant_day(
        "chlorination_readings",
        (
            "plant_code",
            "read_on",
            "dose_mg_l",
            "residual_mg_l",
            "contact_minutes",
            "flow_m3d",
            "temperature_c",
            "ph",
        ),
    ),
    "dewatering": _plant_day(
        "dewatering_runs",
        (
            "plant_code",
            "read_on",
            "feed_dry_tonnes",
            "cake_dry_tonnes",
            "cake_solids_pct",
            "polymer_kg",
            "run_hours",
            "filtrate_solids_mg_l",
        ),
    ),
    "chp": _plant_day(
        "chp_runs",
        (
            "plant_code",
            "read_on",
            "gas_m3",
            "methane_pct",
            "electricity_kwh",
            "heat_kwh",
            "run_hours",
            "flare_m3",
        ),
    ),
    "digester": _plant_day(
        "digester_readings",
        (
            "plant_code",
            "read_on",
            "feed_vs_kg",
            "gas_m3",
            "methane_pct",
            "temperature_c",
            "volatile_acids_mg_l",
            "alkalinity_mg_l",
        ),
    ),
    "recycled": _plant_day(
        "recycled_water",
        (
            "plant_code",
            "read_on",
            "produced_m3",
            "used_process_m3",
            "used_irrigation_m3",
            "used_other_m3",
        ),
    ),
    "sludge_allocations": (
        (
            "plant_code",
            "plan_code",
            "code",
            "batch_code",
            "outlet_code",
            "scheduled_on",
            "wet_tonnes",
            "dry_tonnes",
            "cost_cents",
            "co2_kg",
            "actual_wet_tonnes",
            "actual_cost_cents",
            "delivered_on",
        ),
        "SELECT p.plant_code, a.plan_code, a.code, a.batch_code, a.outlet_code,"
        " a.scheduled_on, a.wet_tonnes, a.dry_tonnes, a.cost_cents, a.co2_kg,"
        " a.actual_wet_tonnes, a.actual_cost_cents, a.delivered_on"
        " FROM sludge_route_allocations a"
        " JOIN sludge_route_plans p ON p.code = a.plan_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR a.scheduled_on >= ?) AND (? IS NULL OR a.scheduled_on <= ?)"
        " ORDER BY a.scheduled_on, a.code",
    ),
    "wet_weather_forecasts": (
        (
            "plant_code",
            "code",
            "issued_at",
            "starts_at",
            "duration_hours",
            "rainfall_mm",
            "wetness_index",
            "predicted_runoff_m3",
            "predicted_peak_m3h",
            "excess_m3",
            "recommendation",
            "status",
            "actual_peak_m3h",
            "actual_rainfall_mm",
        ),
        "SELECT plant_code, code, issued_at, starts_at, duration_hours, rainfall_mm,"
        " wetness_index, predicted_runoff_m3, predicted_peak_m3h, excess_m3,"
        " recommendation, status, actual_peak_m3h, actual_rainfall_mm"
        " FROM wet_weather_forecasts"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR date(starts_at) >= ?) AND (? IS NULL OR date(starts_at) <= ?)"
        " ORDER BY starts_at, code",
    ),
}

DATASETS = tuple(sorted(_DATASETS))


def export_csv(
    store: Store,
    dataset: str,
    path: str | Path,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    if dataset not in _DATASETS:
        raise invalid("dataset", f"must be one of {', '.join(DATASETS)}")
    columns, query = _DATASETS[dataset]
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(query, (plant, plant, *specs.optional_date_range(since, until)))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns), extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: "" if row[column] is None else row[column] for column in columns})
    target = Path(path)
    target.write_text(buffer.getvalue(), encoding="utf-8", newline="")
    target.chmod(0o600)
    return {"dataset": dataset, "path": str(target), "rows": len(rows), "columns": list(columns)}
