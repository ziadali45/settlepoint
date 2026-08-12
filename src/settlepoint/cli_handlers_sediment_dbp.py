"""Handlers for sediment management and DBP monitoring commands."""

from __future__ import annotations

from settlepoint import (
    cleansing_packages,
    dbp,
    dbp_investigations,
    dbp_reports,
    sediment_dbp_reports,
    sediment_mgmt,
    sediment_surveys,
)
from settlepoint.cli_support import Handler, call, call_negative

SEDIMENT_DBP_HANDLERS: dict[str, Handler] = {
    "sediment_campaign_add": call(
        sediment_mgmt.create_campaign,
        "actor",
        "code",
        "catchment",
        campaign_name="name",
        campaign_starts_on="starts_on",
        campaign_ends_on="ends_on",
        campaign_method="method",
        campaign_target_pipes="target_pipes",
    ),
    "sediment_campaign_list": call(sediment_mgmt.list_campaigns, "catchment", "status"),
    "sediment_campaign_show": call(sediment_mgmt.get_campaign, "code"),
    "sediment_campaign_status": call_negative(
        sediment_mgmt.set_campaign_status,
        lambda r: r["status"] == "cancelled",
        "actor",
        "code",
        "status",
    ),
    "sediment_survey_add": call_negative(
        sediment_surveys.record_survey,
        lambda r: not r["acceptable"],
        "actor",
        "code",
        "campaign",
        "pipe",
        "surveyed_on",
        survey_depth_mm="depth_mm",
        survey_grade="grade",
        survey_length_m="surveyed_length_m",
        survey_note="note",
    ),
    "sediment_accumulation": call_negative(
        sediment_mgmt.accumulation,
        lambda r: r["partial"] or any(p["months_to_action"] == 0.0 for p in r["pipes"]),
        "catchment",
        "as_of",
    ),
    "sediment_prioritise": call_negative(
        sediment_mgmt.prioritise,
        lambda r: r["partial"] or bool(r["watch_pipes"]),
        "catchment",
        "as_of",
    ),
    "sediment_package_add": call(
        cleansing_packages.create_package,
        "actor",
        "code",
        "catchment",
        package_name="name",
        package_planned_on="planned_on",
        package_method="method",
        package_estimated_cost="estimated_cost",
        package_crew_hours="crew_hours",
    ),
    "sediment_package_item_add": call(
        cleansing_packages.add_package_item, "actor", "package", "pipe", "sequence"
    ),
    "sediment_package_show": call_negative(cleansing_packages.get_package, "partial", "code"),
    "sediment_package_status": call_negative(
        cleansing_packages.set_package_status,
        lambda r: r["status"] == "cancelled",
        "actor",
        "code",
        "status",
    ),
    "sediment_verify": call_negative(
        cleansing_packages.verify_package_item,
        lambda r: r["partial"] or int(r["passed_items"]) < int(r["verified_items"]),
        "actor",
        "package",
        "pipe",
        "verified_on",
        "after_depth_mm",
        "removed_kg",
    ),
    "sediment_summary": call_negative(
        sediment_dbp_reports.sediment_summary,
        lambda r: (
            r["partial"]
            or int(r["heavy_surveys"]) > 0
            or int(r["passed_items"]) < int(r["verified_items"])
        ),
        "catchment",
        "since",
        "until",
    ),
    "sediment_trend": call_negative(sediment_dbp_reports.sediment_trend, "partial", "catchment"),
    "sediment_compare": call_negative(
        sediment_dbp_reports.sediment_compare, "partial", "since", "until"
    ),
    "sediment_watchlist": call_negative(
        sediment_dbp_reports.sediment_watchlist,
        lambda r: r["partial"] or bool(r["pipes"]),
        "catchment",
        "as_of",
    ),
}


SEDIMENT_DBP_HANDLERS.update(
    {
        "dbp_location_add": call(
            dbp.create_location,
            "actor",
            "code",
            "plant",
            location_name="name",
            location_kind="kind",
            location_interval_days="interval_days",
        ),
        "dbp_location_list": call(dbp.list_locations, "plant", "status"),
        "dbp_location_status": call_negative(
            dbp.set_location_status, lambda r: r["status"] != "active", "actor", "code", "status"
        ),
        "dbp_result_add": call_negative(
            dbp.record_result,
            lambda r: not r["compliant"],
            "actor",
            "code",
            "location",
            "sampled_on",
            result_dose_mg_l="dose_mg_l",
            result_residual_mg_l="residual_mg_l",
            result_toc_mg_l="toc_mg_l",
            result_temperature_c="temperature_c",
            result_ph="ph",
            chloroform_ug_l="chloroform",
            bromodichloromethane_ug_l="bromodichloromethane",
            dibromochloromethane_ug_l="dibromochloromethane",
            bromoform_ug_l="bromoform",
            monochloroacetic_ug_l="monochloroacetic",
            dichloroacetic_ug_l="dichloroacetic",
            trichloroacetic_ug_l="trichloroacetic",
            monobromoacetic_ug_l="monobromoacetic",
            dibromoacetic_ug_l="dibromoacetic",
        ),
        "dbp_result_list": call(dbp.list_results, "location", "plant", "since", "until"),
        "dbp_lraa": call_negative(
            dbp_reports.lraa, lambda r: r["partial"] or not r["compliant"], "location", "as_of"
        ),
        "dbp_formation": call_negative(dbp_reports.formation, "partial", "plant", "since", "until"),
        "dbp_investigation_add": call(
            dbp_investigations.create_investigation,
            "actor",
            "code",
            "location",
            investigation_opened_on="opened_on",
            investigation_trigger="trigger",
            investigation_owner="owner",
        ),
        "dbp_investigation_list": call(dbp_investigations.list_investigations, "plant", "status"),
        "dbp_investigation_status": call(
            dbp_investigations.set_investigation_status,
            "actor",
            "code",
            "status",
            investigation_resolution="resolution",
            investigation_closed_on="closed_on",
        ),
        "dbp_summary": call_negative(
            sediment_dbp_reports.dbp_summary,
            lambda r: (
                r["partial"]
                or int(r["exceedance_results"]) > 0
                or int(r["open_investigations"]) > 0
            ),
            "plant",
            "since",
            "until",
        ),
        "dbp_trend": call_negative(
            sediment_dbp_reports.dbp_trend,
            lambda r: r["partial"] or any(int(m["exceedance_results"]) > 0 for m in r["months"]),
            "plant",
        ),
        "dbp_compare": call_negative(sediment_dbp_reports.dbp_compare, "partial", "since", "until"),
        "dbp_watchlist": call_negative(
            sediment_dbp_reports.dbp_watchlist,
            lambda r: r["partial"] or bool(r["locations"]),
            "as_of",
        ),
    }
)
