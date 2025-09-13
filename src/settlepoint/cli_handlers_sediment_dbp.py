"""Handlers for sediment management and DBP monitoring commands."""

from __future__ import annotations

from settlepoint import cleansing_packages, sediment_dbp_reports, sediment_mgmt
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
        sediment_mgmt.record_survey,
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
    "sediment_package_list": call(cleansing_packages.list_packages, "catchment", "status"),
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
