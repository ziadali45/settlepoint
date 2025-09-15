"""CSV dataset definitions for sediment management and DBP monitoring.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry. Sediment rows reach their plant through
the catchment, DBP rows through their sampling location.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
SEDIMENT_DBP_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "sediment_surveys": (
        (
            "plant_code",
            "catchment_code",
            "campaign_code",
            "pipe_code",
            "code",
            "surveyed_on",
            "depth_mm",
            "grade",
            "surveyed_length_m",
        ),
        "SELECT ct.plant_code, c.catchment_code, s.campaign_code, s.pipe_code,"
        " s.code, s.surveyed_on, s.depth_mm, s.grade, s.surveyed_length_m"
        " FROM sediment_surveys s"
        " JOIN sediment_campaigns c ON c.code = s.campaign_code"
        " JOIN catchments ct ON ct.code = c.catchment_code"
        " WHERE (? IS NULL OR ct.plant_code = ?)"
        " AND (? IS NULL OR s.surveyed_on >= ?) AND (? IS NULL OR s.surveyed_on <= ?)"
        " ORDER BY s.surveyed_on, s.pipe_code, s.code",
    ),
    "cleansing_package_items": (
        (
            "plant_code",
            "catchment_code",
            "package_code",
            "pipe_code",
            "sequence_no",
            "before_depth_mm",
            "after_depth_mm",
            "removed_kg",
            "verified_on",
        ),
        "SELECT c.plant_code, p.catchment_code, i.package_code, i.pipe_code,"
        " i.sequence_no, i.before_depth_mm, i.after_depth_mm, i.removed_kg,"
        " i.verified_on FROM cleansing_package_items i"
        " JOIN cleansing_packages p ON p.code = i.package_code"
        " JOIN catchments c ON c.code = p.catchment_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR p.planned_on >= ?) AND (? IS NULL OR p.planned_on <= ?)"
        " ORDER BY p.planned_on, i.package_code, i.sequence_no",
    ),
    "dbp_results": (
        (
            "plant_code",
            "location_code",
            "code",
            "sampled_on",
            "chloroform_ug_l",
            "bromodichloromethane_ug_l",
            "dibromochloromethane_ug_l",
            "bromoform_ug_l",
            "monochloroacetic_ug_l",
            "dichloroacetic_ug_l",
            "trichloroacetic_ug_l",
            "monobromoacetic_ug_l",
            "dibromoacetic_ug_l",
            "dose_mg_l",
            "residual_mg_l",
            "toc_mg_l",
            "temperature_c",
            "ph",
        ),
        "SELECT l.plant_code, r.location_code, r.code, r.sampled_on,"
        " r.chloroform_ug_l, r.bromodichloromethane_ug_l,"
        " r.dibromochloromethane_ug_l, r.bromoform_ug_l,"
        " r.monochloroacetic_ug_l, r.dichloroacetic_ug_l,"
        " r.trichloroacetic_ug_l, r.monobromoacetic_ug_l,"
        " r.dibromoacetic_ug_l, r.dose_mg_l, r.residual_mg_l, r.toc_mg_l,"
        " r.temperature_c, r.ph FROM dbp_results r"
        " JOIN dbp_locations l ON l.code = r.location_code"
        " WHERE (? IS NULL OR l.plant_code = ?)"
        " AND (? IS NULL OR r.sampled_on >= ?) AND (? IS NULL OR r.sampled_on <= ?)"
        " ORDER BY r.sampled_on, r.location_code, r.code",
    ),
    "dbp_investigations": (
        (
            "plant_code",
            "location_code",
            "code",
            "opened_on",
            "trigger_kind",
            "owner",
            "status",
            "resolution",
            "closed_on",
        ),
        "SELECT l.plant_code, i.location_code, i.code, i.opened_on,"
        " i.trigger_kind, i.owner, i.status, i.resolution, i.closed_on"
        " FROM dbp_investigations i"
        " JOIN dbp_locations l ON l.code = i.location_code"
        " WHERE (? IS NULL OR l.plant_code = ?)"
        " AND (? IS NULL OR i.opened_on >= ?) AND (? IS NULL OR i.opened_on <= ?)"
        " ORDER BY i.opened_on, i.code",
    ),
}
