"""Argument definitions for plant-operations commands.

Covers plants and treatment units, assets, discharge permits, sampling
and removal efficiency, and chemical stock. Shared argument helpers for
the other parser modules live here.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from settlepoint import specs

Leaf = Callable[[Any, str, str, str], argparse.ArgumentParser]
Group = Callable[[str, str], Any]


def register_operations(sub: Any, leaf: Leaf, group: Group) -> None:
    leaf(sub, "init", "init", "create or verify the database")
    leaf(sub, "version", "version", "print the version")
    leaf(sub, "health", "health", "database health and status")

    g = group("plant", "treatment plants")
    cmd = leaf(g, "add", "plant_add", "add a plant")
    cmd.add_argument("code")
    cmd.add_argument("name")
    cmd.add_argument("--design-flow-m3d", type=float, required=True)
    cmd = leaf(g, "list", "plant_list", "list plants")
    cmd.add_argument("--status")
    cmd = leaf(g, "show", "plant_show", "show a plant")
    cmd.add_argument("code")
    cmd = leaf(g, "status", "plant_status", "change plant status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.PLANT_STATUSES)
    cmd = leaf(g, "capacity", "plant_capacity", "capacity and bottleneck")
    cmd.add_argument("code")

    g = group("unit", "process units")
    cmd = leaf(g, "add", "unit_add", "add a process unit")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.UNIT_KINDS)
    cmd.add_argument("--capacity-m3d", type=float, required=True)
    cmd = leaf(g, "list", "unit_list", "list process units")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.UNIT_STATUSES)
    cmd = leaf(g, "status", "unit_status", "change unit status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.UNIT_STATUSES)

    g = group("asset", "equipment assets")
    cmd = leaf(g, "add", "asset_add", "add an asset")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.ASSET_KINDS)
    cmd.add_argument("--unit")
    cmd.add_argument("--criticality", default="medium", choices=specs.CRITICALITIES)
    cmd.add_argument("--installed-on")
    cmd.add_argument("--next-service-on")
    cmd = leaf(g, "list", "asset_list", "list assets")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.ASSET_STATUSES)
    cmd.add_argument("--criticality", choices=specs.CRITICALITIES)
    cmd = leaf(g, "show", "asset_show", "show an asset")
    cmd.add_argument("code")
    cmd = leaf(g, "status", "asset_status", "change asset status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.ASSET_STATUSES)
    cmd = leaf(g, "service", "asset_service", "record a service")
    cmd.add_argument("code")
    cmd.add_argument("--next-service-on", required=True)
    cmd = leaf(g, "service-due", "asset_service_due", "assets due for service")
    cmd.add_argument("--as-of")

    g = group("permit", "discharge permits")
    cmd = leaf(g, "add", "permit_add", "add a permit")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--authority", required=True)
    cmd.add_argument("--issued-on", required=True)
    cmd.add_argument("--expires-on", required=True)
    cmd = leaf(g, "list", "permit_list", "list permits")
    cmd.add_argument("--plant")
    cmd.add_argument("--status", choices=specs.PERMIT_STATUSES)
    cmd = leaf(g, "status", "permit_status", "change permit status")
    cmd.add_argument("code")
    cmd.add_argument("status", choices=specs.PERMIT_STATUSES)
    cmd = leaf(g, "limit-add", "permit_limit_add", "add a permit limit")
    cmd.add_argument("permit")
    cmd.add_argument("parameter", choices=specs.PARAMETERS)
    cmd.add_argument("limit_value", type=float)
    cmd.add_argument("unit")
    cmd.add_argument("--averaging", default="daily", choices=specs.AVERAGING_PERIODS)
    cmd = leaf(g, "limits", "permit_limits", "list permit limits")
    cmd.add_argument("permit")

    g = group("sample", "samples and lab results")
    cmd = leaf(g, "add", "sample_add", "record a sample")
    cmd.add_argument("code")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--point", required=True, choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--sampled-at", required=True)
    cmd.add_argument("--sampler", required=True)
    cmd.add_argument("--unit")
    cmd = leaf(g, "list", "sample_list", "list samples")
    cmd.add_argument("--plant")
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

    cmd = leaf(sub, "compliance", "compliance_check", "check permit compliance")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(sub, "removal", "removal", "removal efficiency")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--on-date")

    g = group("chemical", "treatment chemicals")
    cmd = leaf(g, "add", "chemical_add", "add a chemical")
    cmd.add_argument("code")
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
        cmd.add_argument("--plant", required=True)
        cmd.add_argument("--chemical", required=True)
        cmd.add_argument("quantity", type=float)
        cmd.add_argument("--note", default="")
    cmd = leaf(g, "adjust", "stock_adjust", "adjust stock by a signed delta")
    cmd.add_argument("--plant", required=True)
    cmd.add_argument("--chemical", required=True)
    cmd.add_argument("delta", type=float)
    cmd.add_argument("--reason", required=True, choices=specs.MOVEMENT_REASONS)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "list", "stock_list", "list stock levels")
    cmd.add_argument("--plant")
    cmd = leaf(g, "reorder", "stock_reorder", "stock at or below reorder level")
    cmd.add_argument("--plant")
    cmd = leaf(g, "movements", "stock_movements", "stock movement history")
    cmd.add_argument("--plant")
    cmd.add_argument("--limit", type=int, default=100)
