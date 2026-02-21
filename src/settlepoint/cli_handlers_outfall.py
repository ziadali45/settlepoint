"""Handlers for outfall and diffuser management commands."""

from __future__ import annotations

from settlepoint import outfall, outfall_plume, outfall_reports
from settlepoint.cli_support import Handler, call, call_negative, report_handlers

OUTFALL_HANDLERS: dict[str, Handler] = {
    "outfall_add": call(
        outfall.create_outfall,
        "actor",
        "code",
        "plant",
        outfall_name="name",
        outfall_receiving_water="receiving_water",
        outfall_water_kind="water_kind",
        outfall_consent_ref="consent_ref",
        outfall_diffuser_ports="diffuser_ports",
        outfall_port_diameter_mm="port_diameter_mm",
        outfall_depth_m="depth_m",
        outfall_min_dilution_factor="min_dilution_factor",
        outfall_offshore_length_m="offshore_length_m",
        outfall_min_port_availability_pct="min_port_availability_pct",
        outfall_inspection_interval_days="inspection_interval_days",
    ),
    "outfall_list": call(outfall.list_outfalls, "plant", "status"),
    "outfall_show": call_negative(
        outfall.get_outfall, lambda r: r["status"] == "decommissioned", "code"
    ),
    "outfall_status": call_negative(
        outfall.set_outfall_status, lambda r: r["status"] != "active", "actor", "code", "status"
    ),
    "outfall_consent": call(
        outfall.set_outfall_consent,
        "actor",
        "code",
        outfall_consent_ref="consent_ref",
        outfall_min_dilution_factor="min_dilution_factor",
        outfall_min_port_availability_pct="min_port_availability_pct",
    ),
    "outfall_inspection_add": call_negative(
        outfall.create_inspection,
        lambda r: r["partial"] or not r["compliant"],
        "actor",
        "code",
        "outfall",
        inspection_inspected_on="inspected_on",
        inspection_method="method",
        inspection_inspector="inspector",
        inspection_ports_inspected="ports_inspected",
        inspection_ports_blocked="ports_blocked",
        inspection_ports_damaged="ports_damaged",
        inspection_max_blockage_pct="max_blockage_pct",
        inspection_finding="finding",
    ),
    "outfall_inspection_list": call(outfall.list_inspections, "outfall", "plant", "since", "until"),
    "outfall_inspection_show": call_negative(
        outfall.get_inspection, lambda r: r["partial"] or not r["compliant"], "code"
    ),
    "outfall_plume_add": call_negative(
        outfall_plume.create_observation,
        lambda r: not r["compliant"],
        "actor",
        "code",
        "outfall",
        plume_observed_on="observed_on",
        plume_tide_state="tide_state",
        plume_method="method",
        plume_measured_dilution="measured_dilution",
        plume_effluent_flow_m3d="effluent_flow_m3d",
        plume_current_speed_m_s="current_speed_m_s",
        plume_mixing_zone_distance_m="mixing_zone_distance_m",
    ),
    "outfall_plume_list": call(
        outfall_plume.list_observations, "outfall", "plant", "tide_state", "since", "until"
    ),
    "outfall_plume_show": call_negative(
        outfall_plume.get_observation, lambda r: not r["compliant"], "code"
    ),
    "outfall_compliance": call_negative(
        outfall_reports.outfall_compliance,
        lambda r: r["partial"] or not r["compliant"],
        "code",
        "as_of",
    ),
    **report_handlers(
        "outfall",
        outfall_reports.outfall_summary,
        outfall_reports.outfall_trend,
        outfall_reports.outfall_compare,
        lambda r: (
            r["partial"]
            or int(r["dilution_breaches"]) > 0
            or int(r["inspections_below_consent"]) > 0
        ),
    ),
    "outfall_watchlist": call_negative(
        outfall_reports.outfall_watchlist, lambda r: r["partial"] or bool(r["outfalls"]), "as_of"
    ),
    "outfall_due": call_negative(
        outfall_reports.due_inspections, lambda r: bool(r["due"]), "plant", "as_of", "within_days"
    ),
}
