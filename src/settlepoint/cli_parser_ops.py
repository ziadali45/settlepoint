"""Argument definitions for plant-operations commands.

Covers plants and treatment units, assets, discharge permits, sampling
and removal efficiency, and chemical stock. Shared argument helpers for
the other parser modules live here.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Iterable
from typing import Any

from settlepoint import specs

Leaf = Callable[[Any, str, str, str], argparse.ArgumentParser]
Group = Callable[[str, str], Any]


def code_arg(cmd: argparse.ArgumentParser) -> None:
    """Positional entity code, present on most leaf commands."""
    cmd.add_argument("code")


def plant_arg(cmd: argparse.ArgumentParser, *, required: bool = False) -> None:
    cmd.add_argument("--plant", required=required)


def status_arg(cmd: argparse.ArgumentParser, choices: Iterable[str]) -> None:
    """Positional target status for a status-change command."""
    cmd.add_argument("status", choices=tuple(choices))


def status_filter(cmd: argparse.ArgumentParser, choices: Iterable[str]) -> None:
    cmd.add_argument("--status", choices=tuple(choices))


def register_operations(sub: Any, leaf: Leaf, group: Group) -> None:
    leaf(sub, "init", "init", "create or verify the database")
    leaf(sub, "version", "version", "print the version")
    leaf(sub, "health", "health", "database health and status")

    g = group("plant", "treatment plants")
    cmd = leaf(g, "add", "plant_add", "add a plant")
    code_arg(cmd)
    cmd.add_argument("name")
    cmd.add_argument("--design-flow-m3d", type=float, required=True)
    cmd = leaf(g, "list", "plant_list", "list plants")
    cmd.add_argument("--status")
    cmd = leaf(g, "show", "plant_show", "show a plant")
    code_arg(cmd)
    cmd = leaf(g, "status", "plant_status", "change plant status")
    code_arg(cmd)
    status_arg(cmd, specs.PLANT_STATUSES)
    cmd = leaf(g, "capacity", "plant_capacity", "capacity and bottleneck")
    code_arg(cmd)

    g = group("unit", "process units")
    cmd = leaf(g, "add", "unit_add", "add a process unit")
    code_arg(cmd)
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.UNIT_KINDS)
    cmd.add_argument("--capacity-m3d", type=float, required=True)
    cmd = leaf(g, "list", "unit_list", "list process units")
    plant_arg(cmd)
    status_filter(cmd, specs.UNIT_STATUSES)
    cmd = leaf(g, "status", "unit_status", "change unit status")
    code_arg(cmd)
    status_arg(cmd, specs.UNIT_STATUSES)

    g = group("asset", "equipment assets")
    cmd = leaf(g, "add", "asset_add", "add an asset")
    code_arg(cmd)
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.ASSET_KINDS)
    cmd.add_argument("--unit")
    cmd.add_argument("--criticality", default="medium", choices=specs.CRITICALITIES)
    cmd.add_argument("--installed-on")
    cmd.add_argument("--next-service-on")
    cmd = leaf(g, "list", "asset_list", "list assets")
    plant_arg(cmd)
    status_filter(cmd, specs.ASSET_STATUSES)
    cmd.add_argument("--criticality", choices=specs.CRITICALITIES)
    cmd = leaf(g, "show", "asset_show", "show an asset")
    code_arg(cmd)
    cmd = leaf(g, "status", "asset_status", "change asset status")
    code_arg(cmd)
    status_arg(cmd, specs.ASSET_STATUSES)
    cmd = leaf(g, "service", "asset_service", "record a service")
    code_arg(cmd)
    cmd.add_argument("--next-service-on", required=True)
    cmd = leaf(g, "service-due", "asset_service_due", "assets due for service")
    cmd.add_argument("--as-of")
    cmd = leaf(g, "financials", "asset_financials", "record asset cost and useful life")
    code_arg(cmd)
    cmd.add_argument("--purchase-cost", required=True, help="USD, e.g. 12500.00")
    cmd.add_argument("--useful-life-years", type=float, required=True)
    cmd.add_argument("--residual-value", default="0")
    cmd.add_argument("--replacement-cost", default="0")
    cmd = leaf(g, "depreciation", "asset_depreciation", "asset book value and remaining life")
    code_arg(cmd)
    cmd.add_argument("--as-of")
    cmd = leaf(g, "forecast", "asset_forecast", "replacement cost forecast by year")
    plant_arg(cmd)
    cmd.add_argument("--horizon-years", type=int, default=10)
    cmd.add_argument("--as-of")

    g = group("permit", "discharge permits")
    cmd = leaf(g, "add", "permit_add", "add a permit")
    code_arg(cmd)
    plant_arg(cmd, required=True)
    cmd.add_argument("--authority", required=True)
    cmd.add_argument("--issued-on", required=True)
    cmd.add_argument("--expires-on", required=True)
    cmd = leaf(g, "list", "permit_list", "list permits")
    plant_arg(cmd)
    status_filter(cmd, specs.PERMIT_STATUSES)
    cmd = leaf(g, "status", "permit_status", "change permit status")
    code_arg(cmd)
    status_arg(cmd, specs.PERMIT_STATUSES)
    cmd = leaf(g, "limit-add", "permit_limit_add", "add a permit limit")
    cmd.add_argument("permit")
    cmd.add_argument("parameter", choices=specs.PARAMETERS)
    cmd.add_argument("limit_value", type=float)
    cmd.add_argument("unit")
    cmd.add_argument("--averaging", default="daily", choices=specs.AVERAGING_PERIODS)
    cmd = leaf(g, "limits", "permit_limits", "list permit limits")
    cmd.add_argument("permit")
    cmd = leaf(g, "renewal-add", "permit_renewal_add", "draft a permit renewal")
    code_arg(cmd)
    cmd.add_argument("--permit", required=True)
    cmd.add_argument("--requested-expires-on", required=True)
    cmd = leaf(g, "renewals", "permit_renewals", "list permit renewals")
    cmd.add_argument("--permit")
    status_filter(cmd, specs.RENEWAL_STATUSES)
    cmd = leaf(g, "renewal-transition", "permit_renewal_transition", "move a renewal")
    code_arg(cmd)
    status_arg(cmd, specs.RENEWAL_STATUSES)
    cmd.add_argument("--on-date")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "expiring", "permit_expiring", "permits expiring soon")
    cmd.add_argument("--within-days", type=int, default=180)
    cmd.add_argument("--as-of")

    g = group("sample", "samples and lab results")
    cmd = leaf(g, "add", "sample_add", "record a sample")
    code_arg(cmd)
    plant_arg(cmd, required=True)
    cmd.add_argument("--point", required=True, choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--sampled-at", required=True)
    cmd.add_argument("--sampler", required=True)
    cmd.add_argument("--unit")
    cmd = leaf(g, "list", "sample_list", "list samples")
    plant_arg(cmd)
    cmd.add_argument("--point", choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--limit", type=int, default=100)
    cmd = leaf(g, "result-add", "result_add", "add a lab result")
    cmd.add_argument("sample")
    cmd.add_argument("parameter", choices=specs.PARAMETERS)
    cmd.add_argument("value", type=float)
    cmd.add_argument("unit")
    cmd.add_argument("--method", default="")
    cmd = leaf(g, "results", "result_list", "list lab results")
    cmd.add_argument("sample")
    cmd = leaf(g, "custody", "sample_custody", "record a custody hand-off")
    cmd.add_argument("sample")
    cmd.add_argument("--from", dest="handed_from", required=True)
    cmd.add_argument("--to", dest="handed_to", required=True)
    cmd.add_argument("--at", required=True)
    cmd.add_argument("--condition", default="sealed", choices=specs.CUSTODY_CONDITIONS)
    cmd.add_argument("--seal-code", default="")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "custody-chain", "sample_custody_chain", "show the custody chain")
    cmd.add_argument("sample")

    g = group("schedule", "sampling schedules")
    cmd = leaf(g, "add", "schedule_add", "add a sampling schedule")
    code_arg(cmd)
    plant_arg(cmd, required=True)
    cmd.add_argument("--point", required=True, choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--frequency-days", type=int, required=True)
    cmd.add_argument("--starts-on", required=True)
    cmd = leaf(g, "list", "schedule_list", "list sampling schedules")
    plant_arg(cmd)
    cmd.add_argument("--active-only", action="store_true")
    cmd = leaf(g, "due", "schedule_due", "schedules due for sampling")
    cmd.add_argument("--as-of")
    cmd = leaf(g, "complete", "schedule_complete", "complete a schedule with a sample")
    code_arg(cmd)
    cmd.add_argument("--sample", required=True)
    cmd = leaf(g, "deactivate", "schedule_deactivate", "deactivate a schedule")
    code_arg(cmd)
    cmd = leaf(g, "activate", "schedule_activate", "activate a schedule")
    code_arg(cmd)

    cmd = leaf(sub, "compliance", "compliance_check", "check permit compliance")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(sub, "removal", "removal", "removal efficiency")
    plant_arg(cmd, required=True)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--on-date")

    g = group("chemical", "treatment chemicals")
    cmd = leaf(g, "add", "chemical_add", "add a chemical")
    code_arg(cmd)
    cmd.add_argument("name")
    cmd.add_argument("--unit", required=True)
    cmd.add_argument("--reorder-level", type=float, default=0.0)
    cmd.add_argument("--unit-cost", default="0")
    leaf(g, "list", "chemical_list", "list chemicals")

    g = group("stock", "chemical stock")
    for name, handler, help_text in (
        ("receive", "stock_receive", "receive a delivery"),
        ("dose", "stock_dose", "dose from stock"),
    ):
        cmd = leaf(g, name, handler, help_text)
        plant_arg(cmd, required=True)
        cmd.add_argument("--chemical", required=True)
        cmd.add_argument("quantity", type=float)
        cmd.add_argument("--note", default="")
    cmd = leaf(g, "adjust", "stock_adjust", "adjust stock by a signed delta")
    plant_arg(cmd, required=True)
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("delta", type=float)
    cmd.add_argument("--reason", required=True, choices=specs.MOVEMENT_REASONS)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "list", "stock_list", "list stock levels")
    plant_arg(cmd)
    cmd = leaf(g, "reorder", "stock_reorder", "stock at or below reorder level")
    plant_arg(cmd)
    cmd = leaf(g, "movements", "stock_movements", "stock movement history")
    plant_arg(cmd)
    cmd.add_argument("--limit", type=int, default=100)
