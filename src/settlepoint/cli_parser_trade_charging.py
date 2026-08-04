"""Argument definitions for trade-effluent charging depth."""

from __future__ import annotations

from typing import Any

from settlepoint import (
    trade_adjustments,
    trade_charging,
    trade_charging_reports,
    trade_reconciliations,
)
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_filter


def _period(cmd: Any) -> None:
    cmd.add_argument("--period-start", required=True)
    cmd.add_argument("--period-end", required=True)


def _consent_period(leaf: Leaf, g: Any, name: str, handler: str, help_text: str) -> Any:
    cmd = leaf(g, name, handler, help_text)
    cmd.add_argument("--consent", required=True)
    _period(cmd)
    return cmd


def register_trade_charging(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("trade-charging", "trade-effluent charging depth")
    cmd = code_leaf(leaf, g, "campaign-add", "trade_charging_campaign_add", "plan sampling")
    cmd.add_argument("--consent", required=True)
    _period(cmd)
    cmd.add_argument("--planned-samples", type=int, required=True)
    cmd.add_argument("--sample-kind", choices=trade_charging.SAMPLE_KINDS, default="composite")
    cmd = leaf(g, "campaign-list", "trade_charging_campaign_list", "list campaigns")
    cmd.add_argument("--consent")
    status_filter(cmd, trade_charging.CAMPAIGN_STATUSES)
    code_leaf(leaf, g, "campaign-show", "trade_charging_campaign_show", "show a campaign")
    cmd = code_leaf(leaf, g, "campaign-status", "trade_charging_campaign_status", "move a campaign")
    cmd.add_argument("status", choices=trade_charging.CAMPAIGN_STATUSES)
    cmd = code_leaf(leaf, g, "sample-add", "trade_charging_sample_add", "record a sample")
    cmd.add_argument("--campaign", required=True)
    cmd.add_argument("--sampled-on", required=True)
    cmd.add_argument("--aliquots", type=int, default=1)
    cmd.add_argument("--composite-hours", type=float, default=0.0)
    cmd.add_argument("--bod-mg-l", type=float)
    cmd.add_argument("--ss-mg-l", type=float)
    cmd = leaf(g, "sample-list", "trade_charging_sample_list", "list campaign samples")
    cmd.add_argument("--campaign", required=True)
    status_filter(cmd, trade_charging.SAMPLE_STATUSES)
    cmd = code_leaf(leaf, g, "sample-status", "trade_charging_sample_status", "reject a sample")
    cmd.add_argument("status", choices=trade_charging.SAMPLE_STATUSES)
    code_leaf(
        leaf, g, "campaign-progress", "trade_charging_campaign_progress", "planned versus taken"
    )
    _consent_period(
        leaf, g, "strength-profile", "trade_charging_strength_profile", "strength evidence"
    )
    cmd = code_leaf(
        leaf, g, "adjustment-add", "trade_charging_adjustment_add", "draft an adjustment note"
    )
    cmd.add_argument("--charge", required=True)
    cmd.add_argument("--kind", required=True, choices=trade_adjustments.ADJUSTMENT_KINDS)
    cmd.add_argument("--reason-code", required=True, choices=trade_adjustments.ADJUSTMENT_REASONS)
    cmd.add_argument("--amount", required=True, help="USD amount")
    cmd = leaf(g, "adjustment-list", "trade_charging_adjustment_list", "list adjustment notes")
    cmd.add_argument("--charge")
    status_filter(cmd, trade_adjustments.ADJUSTMENT_STATUSES)
    cmd.add_argument("--kind", choices=trade_adjustments.ADJUSTMENT_KINDS)
    code_leaf(
        leaf, g, "adjustment-show", "trade_charging_adjustment_show", "show an adjustment note"
    )
    cmd = code_leaf(
        leaf,
        g,
        "adjustment-transition",
        "trade_charging_adjustment_transition",
        "approve, apply, reject or void a note (supervisor)",
    )
    cmd.add_argument("status", choices=trade_adjustments.ADJUSTMENT_STATUSES)
    cmd.add_argument("--applied-on")
    code_leaf(
        leaf, g, "effective-total", "trade_charging_effective_total", "charge with applied notes"
    )
    cmd = code_leaf(
        leaf, g, "reconciliation-add", "trade_charging_reconciliation_add", "reconcile a charge"
    )
    cmd.add_argument("--charge", required=True)
    cmd = leaf(
        g, "reconciliation-list", "trade_charging_reconciliation_list", "list reconciliations"
    )
    cmd.add_argument("--consent")
    status_filter(cmd, trade_reconciliations.RECONCILIATION_STATUSES)
    code_leaf(
        leaf,
        g,
        "reconciliation-show",
        "trade_charging_reconciliation_show",
        "show a reconciliation",
    )
    cmd = code_leaf(
        leaf,
        g,
        "reconciliation-transition",
        "trade_charging_reconciliation_transition",
        "accept, dispute or close a reconciliation (supervisor)",
    )
    cmd.add_argument("status", choices=trade_reconciliations.RECONCILIATION_STATUSES)
    _register_reports(leaf, g)


def _register_reports(leaf: Leaf, g: Any) -> None:
    cmd = leaf(g, "forecast", "trade_charging_forecast", "project the next charge")
    cmd.add_argument("--consent", required=True)
    cmd.add_argument("--forecast-days", type=int, default=30)
    cmd.add_argument("--basis-days", type=int, default=90)
    cmd.add_argument("--as-of")
    cmd = _consent_period(
        leaf, g, "tariff-what-if", "trade_charging_tariff_what_if", "re-price under a tariff"
    )
    cmd.add_argument("--alt-fixed", default="0", help="USD amount")
    cmd.add_argument("--alt-reception", default="0", help="USD per m3")
    cmd.add_argument("--alt-volume", default="0", help="USD per m3")
    cmd.add_argument("--alt-bod", default="0", help="USD per kg")
    cmd.add_argument("--alt-ss", default="0", help="USD per kg")
    cmd.add_argument("--alt-surcharge-pct", type=float, default=0.0)
    cmd = leaf(g, "tariff-compare", "trade_charging_tariff_compare", "effective rate by consent")
    _period(cmd)
    cmd = leaf(g, "arrears", "trade_charging_arrears", "unpaid trade invoices by age")
    cmd.add_argument("--customer")
    cmd.add_argument("--as-of")
    cmd = leaf(g, "trend", "trade_charging_trend", "monthly charging trend")
    cmd.add_argument("--consent", required=True)
    cmd = leaf(g, "compare", "trade_charging_compare", "charging by plant or customer")
    _period(cmd)
    cmd.add_argument("--by", choices=trade_charging_reports.COMPARE_GROUPINGS, default="plant")
    cmd = leaf(g, "watchlist", "trade_charging_watchlist", "consents needing attention")
    plant_arg(cmd)
    cmd.add_argument("--as-of")
    cmd.add_argument("--stale-days", type=int, default=90)
    cmd = leaf(g, "statement", "trade_charging_statement", "customer trade statement")
    cmd.add_argument("--customer", required=True)
    cmd = leaf(g, "summary", "trade_charging_summary", "charging health summary")
    plant_arg(cmd)
    _period(cmd)
