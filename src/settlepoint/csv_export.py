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
from settlepoint.csv_datasets_operations import OPERATIONS_DATASETS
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
    **OPERATIONS_DATASETS,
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
    "dose_trials": (
        (
            "plant_code",
            "code",
            "chemical_code",
            "parameter",
            "trialled_on",
            "dose_mg_l",
            "flow_m3d",
            "influent_mg_l",
            "effluent_mg_l",
            "temperature_c",
        ),
        "SELECT plant_code, code, chemical_code, parameter, trialled_on,"
        " dose_mg_l, flow_m3d, influent_mg_l, effluent_mg_l, temperature_c"
        " FROM dose_trials"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR trialled_on >= ?) AND (? IS NULL OR trialled_on <= ?)"
        " ORDER BY trialled_on, code",
    ),
    "permit_forecast_snapshots": (
        (
            "plant_code",
            "code",
            "permit_code",
            "parameter",
            "averaging",
            "as_of",
            "limit_value",
            "projected_value",
            "headroom_pct",
            "breach_date",
            "risk_band",
            "load_reduction_pct",
        ),
        "SELECT p.plant_code, s.code, s.permit_code, s.parameter, s.averaging,"
        " s.as_of, s.limit_value, s.projected_value, s.headroom_pct,"
        " s.breach_date, s.risk_band, s.load_reduction_pct"
        " FROM permit_forecast_snapshots s JOIN permits p ON p.code = s.permit_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR s.as_of >= ?) AND (? IS NULL OR s.as_of <= ?)"
        " ORDER BY s.as_of, s.code",
    ),
    "calibration": (
        (
            "plant_code",
            "catchment_code",
            "pipe_code",
            "code",
            "observed_on",
            "method",
            "observed_flow_l_s",
            "modelled_flow_l_s",
        ),
        "SELECT c.plant_code, p.catchment_code, o.pipe_code, o.code, o.observed_on,"
        " o.method, o.observed_flow_l_s, o.modelled_flow_l_s"
        " FROM calibration_observations o"
        " JOIN pipe_segments p ON p.code = o.pipe_code"
        " JOIN catchments c ON c.code = p.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR o.observed_on >= ?) AND (? IS NULL OR o.observed_on <= ?)"
        " ORDER BY o.observed_on, o.code",
    ),
    "rdii": (
        ("plant_code", "catchment_code", "read_on", "flow_m3", "rainfall_mm", "peak_flow_m3d"),
        "SELECT c.plant_code, d.catchment_code, d.read_on, d.flow_m3,"
        " d.rainfall_mm, d.peak_flow_m3d FROM catchment_daily_flows d"
        " JOIN catchments c ON c.code = d.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR d.read_on >= ?) AND (? IS NULL OR d.read_on <= ?)"
        " ORDER BY d.read_on, d.catchment_code",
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
    "dispatch": (
        (
            "plant_code",
            "plan_on",
            "plan_code",
            "unit_code",
            "hour",
            "load_kw",
            "electricity_kwh",
            "heat_kwh",
            "gas_m3",
        ),
        "SELECT p.plant_code, p.plan_on, s.plan_code, s.unit_code, s.hour,"
        " s.load_kw, s.electricity_kwh, s.heat_kwh, s.gas_m3"
        " FROM dispatch_slots s JOIN dispatch_plans p ON p.code = s.plan_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR p.plan_on >= ?) AND (? IS NULL OR p.plan_on <= ?)"
        " ORDER BY p.plan_on, s.hour, s.unit_code",
    ),
    "drought_observations": (
        (
            "plant_code",
            "catchment_code",
            "plan_code",
            "code",
            "observed_on",
            "flow_m3d",
            "rainfall_mm",
            "temperature_c",
            "flushed",
        ),
        "SELECT c.plant_code, p.catchment_code, o.plan_code, o.code,"
        " o.observed_on, o.flow_m3d, o.rainfall_mm, o.temperature_c, o.flushed"
        " FROM drought_observations o"
        " JOIN drought_plans p ON p.code = o.plan_code"
        " JOIN catchments c ON c.code = p.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR o.observed_on >= ?) AND (? IS NULL OR o.observed_on <= ?)"
        " ORDER BY o.observed_on, o.code",
    ),
    "cso_forecasts": (
        (
            "plant_code",
            "catchment_code",
            "profile_code",
            "code",
            "issued_at",
            "starts_at",
            "duration_hours",
            "rainfall_mm",
            "wetness_index",
            "predicted_spill_m3",
            "spill_probability_pct",
            "severity_band",
            "status",
            "actual_spill_m3",
            "spilled",
        ),
        "SELECT c.plant_code, p.catchment_code, f.profile_code, f.code,"
        " f.issued_at, f.starts_at, f.duration_hours, f.rainfall_mm,"
        " f.wetness_index, f.predicted_spill_m3, f.spill_probability_pct,"
        " f.severity_band, f.status, f.actual_spill_m3, f.spilled"
        " FROM cso_forecasts f JOIN cso_profiles p ON p.code = f.profile_code"
        " JOIN catchments c ON c.code = p.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR date(f.starts_at) >= ?)"
        " AND (? IS NULL OR date(f.starts_at) <= ?)"
        " ORDER BY f.starts_at, f.code",
    ),
    "heat": _plant_day(
        "heat_days",
        (
            "plant_code",
            "read_on",
            "ambient_temp_c",
            "jacket_kwh",
            "exhaust_kwh",
            "effluent_kwh",
            "sludge_demand_kwh",
            "building_demand_kwh",
            "boiler_heat_kwh",
        ),
    ),
    "blower_observations": (
        (
            "plant_code",
            "code",
            "blower_code",
            "observed_on",
            "airflow_nm3_h",
            "power_kw",
            "run_hours",
            "do_mg_l",
            "temperature_c",
            "flow_m3d",
            "bod_removed_kg",
            "nitrogen_removed_kg",
        ),
        "SELECT plant_code, code, blower_code, observed_on, airflow_nm3_h,"
        " power_kw, run_hours, do_mg_l, temperature_c, flow_m3d,"
        " bod_removed_kg, nitrogen_removed_kg FROM blower_observations"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR observed_on >= ?) AND (? IS NULL OR observed_on <= ?)"
        " ORDER BY observed_on, blower_code, code",
    ),
    "biosolids_qa": (
        (
            "plant_code",
            "code",
            "batch_code",
            "sampled_on",
            "route",
            "sample_kind",
            "dry_solids_pct",
            "volatile_solids_pct",
            "vs_reduction_pct",
            "e_coli_cfu_per_g_ds",
            "salmonella_detected",
            "cadmium_mg_kg_ds",
            "lead_mg_kg_ds",
            "zinc_mg_kg_ds",
            "copper_mg_kg_ds",
            "nitrogen_pct_ds",
            "phosphorus_pct_ds",
        ),
        "SELECT plant_code, code, batch_code, sampled_on, route, sample_kind,"
        " dry_solids_pct, volatile_solids_pct, vs_reduction_pct,"
        " e_coli_cfu_per_g_ds, salmonella_detected, cadmium_mg_kg_ds,"
        " lead_mg_kg_ds, zinc_mg_kg_ds, copper_mg_kg_ds, nitrogen_pct_ds,"
        " phosphorus_pct_ds FROM biosolids_qa_samples"
        " WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR sampled_on >= ?) AND (? IS NULL OR sampled_on <= ?)"
        " ORDER BY sampled_on, code",
    ),
    "flush_events": (
        (
            "plant_code",
            "catchment_code",
            "route_code",
            "code",
            "flushed_on",
            "water_volume_m3",
            "velocity_m_s",
            "sediment_removed_kg",
            "sediment_before_mm",
            "sediment_after_mm",
            "crew_hours",
            "cost_cents",
        ),
        "SELECT c.plant_code, r.catchment_code, e.route_code, e.code, e.flushed_on,"
        " e.water_volume_m3, e.velocity_m_s, e.sediment_removed_kg,"
        " e.sediment_before_mm, e.sediment_after_mm, e.crew_hours, e.cost_cents"
        " FROM flush_events e JOIN flush_routes r ON r.code = e.route_code"
        " JOIN catchments c ON c.code = r.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR e.flushed_on >= ?) AND (? IS NULL OR e.flushed_on <= ?)"
        " ORDER BY e.flushed_on, e.code",
    ),
    "fuel_deliveries": (
        (
            "plant_code",
            "tank_code",
            "code",
            "delivered_on",
            "invoiced_litres",
            "dipped_before_litres",
            "dipped_after_litres",
            "unit_cost_cents_per_litre",
            "supplier",
        ),
        "SELECT t.plant_code, d.tank_code, d.code, d.delivered_on, d.invoiced_litres,"
        " d.dipped_before_litres, d.dipped_after_litres,"
        " d.unit_cost_cents_per_litre, d.supplier"
        " FROM fuel_deliveries d JOIN fuel_tanks t ON t.code = d.tank_code"
        " WHERE (? IS NULL OR t.plant_code = ?)"
        " AND (? IS NULL OR d.delivered_on >= ?) AND (? IS NULL OR d.delivered_on <= ?)"
        " ORDER BY d.delivered_on, d.code",
    ),
    "fuel_readings": (
        ("plant_code", "tank_code", "code", "read_on", "level_litres"),
        "SELECT t.plant_code, r.tank_code, r.code, r.read_on, r.level_litres"
        " FROM fuel_readings r JOIN fuel_tanks t ON t.code = r.tank_code"
        " WHERE (? IS NULL OR t.plant_code = ?)"
        " AND (? IS NULL OR r.read_on >= ?) AND (? IS NULL OR r.read_on <= ?)"
        " ORDER BY r.read_on, r.code",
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
