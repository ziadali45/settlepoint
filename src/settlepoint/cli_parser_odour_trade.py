"""Argument definitions for odour dispersion and trade-effluent risk."""

from __future__ import annotations

from typing import Any

from settlepoint import (
    odour_dispersion,
    odour_mitigations,
    odour_receptors,
    odour_scenarios,
    trade_risk,
    trade_risk_inspections,
)
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter


def _period(cmd: Any) -> None:
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)


def _window(cmd: Any) -> None:
    cmd.add_argument("--since")
    cmd.add_argument("--until")


def _reports(leaf: Leaf, g: Any, prefix: str) -> None:
    cmd = leaf(g, "summary", f"{prefix}_summary", "period summary")
    plant_arg(cmd, required=True)
    _period(cmd)
    cmd = leaf(g, "trend", f"{prefix}_trend", "monthly trend")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "compare", f"{prefix}_compare", "rank plants")
    _period(cmd)


def register_dispersion(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("dispersion", "odour dispersion screening")
    cmd = code_leaf(leaf, g, "source-add", "dispersion_source_add", "register an emission source")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--kind", required=True, choices=odour_dispersion.SOURCE_KINDS)
    cmd.add_argument("--emission-rate-ou-s", type=float, required=True)
    cmd.add_argument("--area-m2", type=float, required=True)
    cmd.add_argument("--h2s-mg-s", type=float, default=0.0)
    cmd.add_argument("--stack-height-m", type=float, default=0.0)
    cmd = leaf(g, "source-list", "dispersion_source_list", "list emission sources")
    plant_arg(cmd)
    status_filter(cmd, odour_dispersion.SOURCE_STATUSES)
    cmd.add_argument("--kind", choices=odour_dispersion.SOURCE_KINDS)
    code_leaf(leaf, g, "source-show", "dispersion_source_show", "show an emission source")
    cmd = code_leaf(leaf, g, "source-status", "dispersion_source_status", "change source status")
    status_arg(cmd, odour_dispersion.SOURCE_STATUSES)
    cmd = code_leaf(leaf, g, "receptor-add", "dispersion_receptor_add", "register a receptor")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--kind", required=True, choices=odour_receptors.RECEPTOR_KINDS)
    cmd.add_argument("--distance-m", type=float, required=True)
    cmd.add_argument("--bearing-deg", type=float, required=True)
    cmd.add_argument("--threshold-ou-m3", type=float, required=True)
    cmd = leaf(g, "receptor-list", "dispersion_receptor_list", "list receptors")
    plant_arg(cmd)
    status_filter(cmd, odour_receptors.RECEPTOR_STATUSES)
    cmd.add_argument("--kind", choices=odour_receptors.RECEPTOR_KINDS)
    code_leaf(leaf, g, "receptor-show", "dispersion_receptor_show", "show a receptor")
    cmd = code_leaf(leaf, g, "scenario-add", "dispersion_scenario_add", "register weather")
    plant_arg(cmd, required=True)
    cmd.add_argument("--name", required=True)
    cmd.add_argument("--wind-speed-m-s", type=float, required=True)
    cmd.add_argument("--wind-from-deg", type=float, required=True)
    cmd.add_argument("--stability-class", required=True, choices=odour_dispersion.STABILITY_CLASSES)
    cmd.add_argument("--frequency-pct", type=float, required=True)
    cmd = leaf(g, "scenario-list", "dispersion_scenario_list", "list weather scenarios")
    plant_arg(cmd)
    status_filter(cmd, odour_scenarios.SCENARIO_STATUSES)
    cmd.add_argument("--stability-class", choices=odour_dispersion.STABILITY_CLASSES)
    code_leaf(leaf, g, "scenario-show", "dispersion_scenario_show", "show a weather scenario")
    cmd = code_leaf(leaf, g, "run", "dispersion_run", "run the screening plume")
    cmd.add_argument("--source", required=True)
    cmd.add_argument("--receptor", required=True)
    cmd.add_argument("--scenario", required=True)
    cmd.add_argument("--run-on", required=True)
    cmd = leaf(g, "runs", "dispersion_runs", "list dispersion runs")
    plant_arg(cmd)
    cmd.add_argument("--source")
    cmd.add_argument("--receptor")
    _window(cmd)
    code_leaf(leaf, g, "run-show", "dispersion_run_show", "show a dispersion run")
    cmd = code_leaf(leaf, g, "mitigation-add", "dispersion_mitigation_add", "register mitigation")
    cmd.add_argument("--source", required=True)
    cmd.add_argument("--kind", required=True, choices=odour_mitigations.MITIGATION_KINDS)
    cmd.add_argument("--efficiency-pct", type=float, required=True)
    cmd.add_argument("--cost", default="0")
    cmd.add_argument("--installed-on")
    cmd.add_argument("--status", choices=odour_mitigations.MITIGATION_STATUSES, default="planned")
    cmd = leaf(g, "mitigations", "dispersion_mitigations", "list mitigations")
    cmd.add_argument("--source")
    status_filter(cmd, odour_mitigations.MITIGATION_STATUSES)
    cmd = code_leaf(
        leaf, g, "mitigation-status", "dispersion_mitigation_status", "change mitigation status"
    )
    status_arg(cmd, odour_mitigations.MITIGATION_STATUSES)
    cmd = leaf(g, "mitigation-compare", "dispersion_mitigation_compare", "before/after a run")
    cmd.add_argument("--run", required=True)
    cmd.add_argument("--mitigation", required=True)
    _reports(leaf, g, "dispersion")


def register_trade_risk(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("trade-risk", "trade-effluent discharger risk scoring")
    cmd = code_leaf(leaf, g, "assess", "trade_risk_assess", "score one consent")
    cmd.add_argument("--consent", required=True)
    cmd.add_argument("--assessed-on", required=True)
    cmd.add_argument("--toxic-count", type=int, default=0)
    cmd.add_argument("--inhibitory-count", type=int, default=0)
    cmd.add_argument("--spill-count", type=int, default=0)
    cmd.add_argument("--spill-volume-m3", type=float, default=0.0)
    cmd.add_argument("--notes", default="")
    cmd = leaf(g, "list", "trade_risk_list", "list risk assessments")
    cmd.add_argument("--consent")
    plant_arg(cmd)
    cmd.add_argument("--band", choices=trade_risk.BANDS)
    _window(cmd)
    code_leaf(leaf, g, "show", "trade_risk_show", "show a risk assessment")
    cmd = leaf(g, "history", "trade_risk_history", "score history for one consent")
    cmd.add_argument("--consent", required=True)
    cmd = leaf(g, "watchlist", "trade_risk_watchlist", "high-risk dischargers, worst first")
    plant_arg(cmd)
    cmd.add_argument("--min-score", type=float, default=50.0)
    cmd = leaf(g, "due", "trade_risk_due", "inspections due")
    cmd.add_argument("--as-of")
    plant_arg(cmd)
    cmd = code_leaf(leaf, g, "inspection-add", "trade_risk_inspection_add", "record inspection")
    cmd.add_argument("--assessment", required=True)
    cmd.add_argument("--inspected-on", required=True)
    cmd.add_argument("--outcome", required=True, choices=trade_risk_inspections.INSPECTION_OUTCOMES)
    cmd.add_argument("--findings", default="")
    cmd = leaf(g, "inspections", "trade_risk_inspections", "list inspections")
    cmd.add_argument("--consent")
    cmd.add_argument("--outcome", choices=trade_risk_inspections.INSPECTION_OUTCOMES)
    _reports(leaf, g, "trade_risk")
