"""CSV dataset definitions for hydraulic model calibration.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry. Rows reach their plant through the
catchment that owns the model.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
HYDRO_CAL_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "hydro_cal_models": (
        (
            "plant_code",
            "catchment_code",
            "code",
            "name",
            "version_label",
            "software",
            "roughness_basis",
            "base_roughness_n",
            "infiltration_mm_day",
            "runoff_coefficient",
            "recal_interval_days",
            "built_on",
            "status",
        ),
        "SELECT c.plant_code, m.catchment_code, m.code, m.name, m.version_label,"
        " m.software, m.roughness_basis, m.base_roughness_n, m.infiltration_mm_day,"
        " m.runoff_coefficient, m.recal_interval_days, m.built_on, m.status"
        " FROM hydro_cal_models m JOIN catchments c ON c.code = m.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR m.built_on >= ?) AND (? IS NULL OR m.built_on <= ?)"
        " ORDER BY m.built_on, m.catchment_code, m.code",
    ),
    "hydro_cal_events": (
        (
            "plant_code",
            "catchment_code",
            "model_code",
            "code",
            "kind",
            "monitor_code",
            "monitor_kind",
            "started_on",
            "ended_on",
            "rainfall_mm",
            "antecedent_dry_days",
            "status",
        ),
        "SELECT c.plant_code, m.catchment_code, e.model_code, e.code, e.kind,"
        " e.monitor_code, e.monitor_kind, e.started_on, e.ended_on, e.rainfall_mm,"
        " e.antecedent_dry_days, e.status"
        " FROM hydro_cal_events e"
        " JOIN hydro_cal_models m ON m.code = e.model_code"
        " JOIN catchments c ON c.code = m.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR e.started_on >= ?) AND (? IS NULL OR e.started_on <= ?)"
        " ORDER BY e.started_on, e.model_code, e.code",
    ),
    "hydro_cal_points": (
        (
            "plant_code",
            "catchment_code",
            "model_code",
            "event_code",
            "kind",
            "monitor_code",
            "observed_at",
            "observed_flow_l_s",
            "modelled_flow_l_s",
            "observed_depth_m",
            "modelled_depth_m",
            "quality",
        ),
        "SELECT c.plant_code, m.catchment_code, e.model_code, p.event_code, e.kind,"
        " e.monitor_code, p.observed_at, p.observed_flow_l_s, p.modelled_flow_l_s,"
        " p.observed_depth_m, p.modelled_depth_m, p.quality"
        " FROM hydro_cal_points p"
        " JOIN hydro_cal_events e ON e.code = p.event_code"
        " JOIN hydro_cal_models m ON m.code = e.model_code"
        " JOIN catchments c ON c.code = m.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR date(p.observed_at) >= ?)"
        " AND (? IS NULL OR date(p.observed_at) <= ?)"
        " ORDER BY p.observed_at, p.event_code",
    ),
    "hydro_cal_adjustments": (
        (
            "plant_code",
            "catchment_code",
            "model_code",
            "code",
            "event_code",
            "parameter",
            "scope",
            "scope_ref",
            "before_value",
            "after_value",
            "effective_on",
            "status",
        ),
        "SELECT c.plant_code, m.catchment_code, a.model_code, a.code, a.event_code,"
        " a.parameter, a.scope, a.scope_ref, a.before_value, a.after_value,"
        " a.effective_on, a.status"
        " FROM hydro_cal_adjustments a"
        " JOIN hydro_cal_models m ON m.code = a.model_code"
        " JOIN catchments c ON c.code = m.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR a.effective_on >= ?) AND (? IS NULL OR a.effective_on <= ?)"
        " ORDER BY a.effective_on, a.model_code, a.code",
    ),
    "hydro_cal_recalibrations": (
        (
            "plant_code",
            "catchment_code",
            "model_code",
            "code",
            "due_on",
            "reason",
            "owner",
            "priority",
            "status",
            "completion_event_code",
            "completed_on",
        ),
        "SELECT c.plant_code, m.catchment_code, r.model_code, r.code, r.due_on,"
        " r.reason, r.owner, r.priority, r.status, r.completion_event_code,"
        " r.completed_on"
        " FROM hydro_cal_recalibrations r"
        " JOIN hydro_cal_models m ON m.code = r.model_code"
        " JOIN catchments c ON c.code = m.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR r.due_on >= ?) AND (? IS NULL OR r.due_on <= ?)"
        " ORDER BY r.due_on, r.code",
    ),
}
