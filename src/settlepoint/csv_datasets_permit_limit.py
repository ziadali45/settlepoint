"""CSV dataset definitions for permit-limit forecasting depth.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
PERMIT_LIMIT_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "permit_limit_terms": (
        (
            "plant_code",
            "permit_code",
            "code",
            "parameter",
            "limit_kind",
            "percentile",
            "limit_value",
            "unit",
            "averaging",
            "window_days",
            "alert_fraction",
            "effective_from",
            "effective_to",
            "status",
        ),
        "SELECT p.plant_code, t.permit_code, t.code, t.parameter,"
        " t.limit_kind, t.percentile, t.limit_value, t.unit, t.averaging,"
        " t.window_days, t.alert_fraction, t.effective_from, t.effective_to,"
        " t.status FROM permit_limit_terms t"
        " JOIN permits p ON p.code = t.permit_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR t.effective_from >= ?)"
        " AND (? IS NULL OR t.effective_from <= ?)"
        " ORDER BY t.effective_from, t.permit_code, t.code",
    ),
    "permit_percentile_runs": (
        (
            "plant_code",
            "permit_code",
            "term_code",
            "code",
            "as_of",
            "horizon_days",
            "parameter",
            "assessment_percentile",
            "projected_value",
            "projected_median",
            "headroom_pct",
            "projected_ratio",
            "breach_probability_pct",
            "risk_band",
            "results_used",
            "status",
        ),
        "SELECT p.plant_code, t.permit_code, r.term_code, r.code, r.as_of,"
        " r.horizon_days, t.parameter, r.assessment_percentile,"
        " r.projected_value, r.projected_median, r.headroom_pct,"
        " r.projected_ratio, r.breach_probability_pct, r.risk_band,"
        " r.results_used, r.status FROM permit_percentile_runs r"
        " JOIN permit_limit_terms t ON t.code = r.term_code"
        " JOIN permits p ON p.code = t.permit_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR r.as_of >= ?) AND (? IS NULL OR r.as_of <= ?)"
        " ORDER BY r.as_of, r.term_code, r.code",
    ),
    "permit_forecast_alerts": (
        (
            "plant_code",
            "permit_code",
            "term_code",
            "code",
            "run_code",
            "raised_on",
            "level",
            "threshold_fraction",
            "projected_ratio",
            "status",
            "acknowledged_by",
            "resolved_on",
        ),
        "SELECT p.plant_code, t.permit_code, a.term_code, a.code, a.run_code,"
        " a.raised_on, a.level, a.threshold_fraction, a.projected_ratio,"
        " a.status, a.acknowledged_by, a.resolved_on"
        " FROM permit_forecast_alerts a"
        " JOIN permit_limit_terms t ON t.code = a.term_code"
        " JOIN permits p ON p.code = t.permit_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR a.raised_on >= ?) AND (? IS NULL OR a.raised_on <= ?)"
        " ORDER BY a.raised_on, a.term_code, a.code",
    ),
}
