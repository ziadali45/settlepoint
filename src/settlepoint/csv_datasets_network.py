"""CSV dataset definitions for catchment network records.

Calibration observations, rainfall-derived inflow, wet-weather
and CSO forecasts and drought observations: each dataset is a
fixed, literal query with bound plant/since/until filter
parameters; ``csv_export`` merges these into the closed export
registry.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
NETWORK_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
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
}
