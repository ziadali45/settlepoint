"""CSV dataset definitions for process readings.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry. The plant-day and asset-day shapes are
the two layouts process readings repeat, defined once here.
"""

from __future__ import annotations


def plant_day(table: str, columns: tuple[str, ...]) -> tuple[tuple[str, ...], str]:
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


def asset_day(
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
PROCESS_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "nutrients": plant_day(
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
    "sludge_age": plant_day(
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
    "clarifiers": asset_day(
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
    "filters": asset_day(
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
    "primary": asset_day(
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
    "thickeners": asset_day(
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
    "grit": asset_day(
        "grit_readings",
        "grit_units",
        "unit_code",
        ("read_on", "flow_m3d", "grit_captured_kg", "volatile_pct", "washwater_m3", "run_hours"),
    ),
    "return_liquors": plant_day(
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
    "membrane": asset_day(
        "membrane_readings",
        "membrane_trains",
        "train_code",
        ("read_on", "permeate_m3", "feed_m3", "tmp_kpa", "temperature_c", "turbidity_ntu"),
    ),
    "chlorination": plant_day(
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
    "dewatering": plant_day(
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
    "chp": plant_day(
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
    "digester": plant_day(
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
    "recycled": plant_day(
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
    "heat": plant_day(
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
}
