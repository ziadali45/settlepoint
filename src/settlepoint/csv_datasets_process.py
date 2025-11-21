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
}
