"""Handlers for odour dispersion and trade-effluent risk commands."""

from __future__ import annotations

from settlepoint import odour_dispersion as disp
from settlepoint import odour_mitigations as mit
from settlepoint import odour_receptors as receptors
from settlepoint import odour_reports, trade_risk, trade_risk_inspections, trade_risk_reports
from settlepoint import odour_scenarios as scenarios
from settlepoint.cli_support import Handler, call, call_negative

_HIGH = ("high", "critical")

ODOUR_TRADE_HANDLERS: dict[str, Handler] = {
    "dispersion_source_add": call(
        disp.create_source,
        "actor",
        "code",
        "plant",
        "name",
        "kind",
        "emission_rate_ou_s",
        "area_m2",
        source_h2s_mg_s="h2s_mg_s",
        source_stack_height_m="stack_height_m",
    ),
    "dispersion_source_list": call(disp.list_sources, "plant", "status", "kind"),
    "dispersion_source_show": call(disp.get_source, "code"),
    "dispersion_source_status": call_negative(
        disp.set_source_status, lambda r: r["status"] == "retired", "actor", "code", "status"
    ),
    "dispersion_receptor_add": call(
        receptors.create_receptor,
        "actor",
        "code",
        "plant",
        "name",
        "kind",
        "distance_m",
        "bearing_deg",
        "threshold_ou_m3",
    ),
    "dispersion_receptor_list": call(receptors.list_receptors, "plant", "status", "kind"),
    "dispersion_receptor_show": call(receptors.get_receptor, "code"),
    "dispersion_scenario_add": call(
        scenarios.create_scenario,
        "actor",
        "code",
        "plant",
        "name",
        "wind_speed_m_s",
        "wind_from_deg",
        "stability_class",
        "frequency_pct",
    ),
    "dispersion_scenario_list": call(
        scenarios.list_scenarios, "plant", "status", "stability_class"
    ),
    "dispersion_scenario_show": call(scenarios.get_scenario, "code"),
    "dispersion_run": call_negative(
        scenarios.run_dispersion,
        lambda r: r["exceeds_threshold"],
        "actor",
        "code",
        "source",
        "receptor",
        "scenario",
        "run_on",
    ),
    "dispersion_runs": call(scenarios.list_runs, "plant", "source", "receptor", "since", "until"),
    "dispersion_run_show": call_negative(
        scenarios.get_run, lambda r: r["exceeds_threshold"], "code"
    ),
    "dispersion_mitigation_add": call(
        mit.create_mitigation,
        "actor",
        "code",
        "source",
        "kind",
        "efficiency_pct",
        mitigation_cost="cost",
        mitigation_installed_on="installed_on",
        mitigation_status="status",
    ),
    "dispersion_mitigations": call(mit.list_mitigations, "source", "status"),
    "dispersion_mitigation_status": call(mit.set_mitigation_status, "actor", "code", "status"),
    "dispersion_mitigation_compare": call_negative(
        mit.compare_mitigation, lambda r: r["exceeds_after"], "run", "mitigation"
    ),
    "dispersion_summary": call_negative(
        odour_reports.dispersion_summary,
        lambda r: r["partial"] or bool(r["exceeding_runs"] or r["open_complaints"]),
        "plant",
        "since",
        "until",
    ),
    "dispersion_trend": call_negative(odour_reports.dispersion_trend, "partial", "plant"),
    "dispersion_compare": call_negative(
        odour_reports.compare_dispersion, "partial", "since", "until"
    ),
    "trade_risk_assess": call_negative(
        trade_risk.assess,
        lambda r: r["band"] in _HIGH or r["partial"],
        "actor",
        "code",
        "consent",
        "assessed_on",
        toxic_substance_count="toxic_count",
        inhibitory_substance_count="inhibitory_count",
        spill_count_12m="spill_count",
        spill_volume_m3="spill_volume_m3",
        notes="notes",
    ),
    "trade_risk_list": call(
        trade_risk.list_assessments, "consent", "plant", "band", "since", "until"
    ),
    "trade_risk_show": call_negative(
        trade_risk.get_assessment, lambda r: r["band"] in _HIGH, "code"
    ),
    "trade_risk_history": call_negative(
        trade_risk.consent_history, lambda r: r["partial"] or r["latest_band"] in _HIGH, "consent"
    ),
    "trade_risk_watchlist": call_negative(
        trade_risk.watchlist, lambda r: bool(r["entries"]), "plant", "min_score"
    ),
    "trade_risk_due": call_negative(
        trade_risk_inspections.due_inspections, lambda r: bool(r["due"]), "as_of", "plant"
    ),
    "trade_risk_inspection_add": call_negative(
        trade_risk_inspections.record_inspection,
        lambda r: r["outcome"] == "enforcement",
        "actor",
        "code",
        "assessment",
        "inspected_on",
        "outcome",
        findings="findings",
    ),
    "trade_risk_inspections": call(trade_risk_inspections.list_inspections, "consent", "outcome"),
    "trade_risk_summary": call_negative(
        trade_risk_reports.risk_summary,
        lambda r: r["partial"] or bool(r["high_or_critical"]),
        "plant",
        "since",
        "until",
    ),
    "trade_risk_trend": call_negative(trade_risk_reports.risk_trend, "partial", "plant"),
    "trade_risk_compare": call_negative(
        trade_risk_reports.compare_risk, "partial", "since", "until"
    ),
}
