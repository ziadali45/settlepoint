"""Argument definitions for plant-resource commands.

Covers sludge batches and their disposal lifecycle, energy meters and
daily readings, and trade-effluent consents. Tariffs are decimal USD
per unit; the domain stores them exactly as milli-cents.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter
from settlepoint.cli_parser_spec import (
    CODE,
    PLANT,
    PLANT_REQUIRED,
    SINCE,
    SINCE_REQUIRED,
    UNTIL,
    UNTIL_REQUIRED,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

_SLUDGE = CommandGroup(
    "sludge",
    "sludge and biosolids batches",
    Command(
        "add",
        "sludge_add",
        "record a sludge batch",
        CODE,
        PLANT_REQUIRED,
        Arg("--produced-on", True),
        Arg("--wet-tonnes", float, True),
        Arg("--dry-solids-pct", float, True),
        "--unit",
    ),
    Command(
        "list", "sludge_list", "list sludge batches", PLANT, Arg("--status", specs.SLUDGE_STATUSES)
    ),
    Command("show", "sludge_show", "show a sludge batch", CODE),
    Command(
        "transition",
        "sludge_transition",
        "move a sludge batch",
        CODE,
        Arg("status", specs.SLUDGE_STATUSES),
        Arg("--disposal-route", specs.DISPOSAL_ROUTES),
        "--disposed-on",
        Arg("--contractor", ""),
        "--cost",
    ),
    Command(
        "summary", "sludge_summary", "sludge production and disposal summary", PLANT, SINCE, UNTIL
    ),
)

_MANIFEST = CommandGroup(
    "manifest",
    "sludge transfer manifests",
    Command(
        "add",
        "manifest_add",
        "prepare a transfer manifest",
        CODE,
        Arg("--batch", True),
        Arg("--carrier", True),
        Arg("--destination", True),
        Arg("--vehicle", ""),
    ),
    Command(
        "list",
        "manifest_list",
        "list transfer manifests",
        "--batch",
        Arg("--status", specs.MANIFEST_STATUSES),
    ),
    Command("show", "manifest_show", "show a transfer manifest", CODE),
    Command(
        "transition",
        "manifest_transition",
        "move a transfer manifest",
        CODE,
        Arg("status", specs.MANIFEST_STATUSES),
        "--at",
        Arg("--received-wet-tonnes", float),
        Arg("--note", ""),
    ),
    Command("summary", "manifest_summary", "manifest totals and variance", PLANT),
)


_ENERGY = CommandGroup(
    "energy",
    "energy meters and consumption",
    Command(
        "meter-add",
        "energy_meter_add",
        "add an energy meter",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--kind", specs.ENERGY_KINDS, True),
        Arg("--tariff", "0", help_text="USD per unit, e.g. 0.125"),
    ),
    Command(
        "meter-list",
        "energy_meter_list",
        "list energy meters",
        PLANT,
        Arg("--kind", specs.ENERGY_KINDS),
    ),
    Command(
        "record",
        "energy_record",
        "record a daily energy reading",
        Arg("--meter", True),
        "date",
        Arg("consumption", float),
    ),
    Command(
        "readings", "energy_readings", "list energy readings", Arg("--meter", True), SINCE, UNTIL
    ),
    Command(
        "summary",
        "energy_summary",
        "energy consumption and intensity summary",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command(
        "tariff-add",
        "energy_tariff_add",
        "add a dated tariff period",
        CODE,
        Arg("--meter", True),
        Arg("--starts-on", True),
        "--ends-on",
        Arg("--tariff", True, help_text="USD per unit, e.g. 0.20"),
    ),
    Command("tariffs", "energy_tariffs", "list tariff periods for a meter", Arg("--meter", True)),
    Command(
        "balance",
        "energy_balance",
        "grid import versus generation",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
)


def register_resources(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _SLUDGE)
    register_group(leaf, group, _MANIFEST)
    register_group(leaf, group, _ENERGY)

    g = group("consent", "trade-effluent consents")
    cmd = code_leaf(leaf, g, "add", "consent_add", "grant a trade-effluent consent")
    cmd.add_argument("--customer", required=True)
    plant_arg(cmd, required=True)
    cmd.add_argument("--issued-on", required=True)
    cmd.add_argument("--expires-on", required=True)
    cmd.add_argument("--max-daily-flow-m3", type=float, required=True)
    cmd = leaf(g, "list", "consent_list", "list trade-effluent consents")
    cmd.add_argument("--customer")
    plant_arg(cmd)
    status_filter(cmd, specs.CONSENT_STATUSES)
    code_leaf(leaf, g, "show", "consent_show", "show a trade-effluent consent")
    cmd = code_leaf(leaf, g, "status", "consent_status", "change consent status")
    status_arg(cmd, specs.CONSENT_STATUSES)
    cmd = leaf(g, "limit-add", "consent_limit_add", "add a consent strength limit")
    cmd.add_argument("consent")
    cmd.add_argument("parameter", choices=specs.PARAMETERS)
    cmd.add_argument("limit_value", type=float)
    cmd.add_argument("unit")
    cmd = leaf(g, "limits", "consent_limits", "list consent strength limits")
    cmd.add_argument("consent")
    cmd = leaf(g, "discharge", "consent_discharge", "record a day's discharge")
    cmd.add_argument("consent")
    cmd.add_argument("date")
    cmd.add_argument("flow_m3", type=float)
    cmd = leaf(g, "discharges", "consent_discharges", "list recorded discharges")
    cmd.add_argument("consent")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "result-add", "consent_result_add", "add a sampled discharge result")
    cmd.add_argument("consent")
    cmd.add_argument("date")
    cmd.add_argument("parameter", choices=specs.PARAMETERS)
    cmd.add_argument("value", type=float)
    cmd.add_argument("unit")
    cmd = leaf(g, "compliance", "consent_compliance", "check consent compliance")
    cmd.add_argument("consent")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "tariff-set", "consent_tariff_set", "set the consent charging tariff")
    cmd.add_argument("consent")
    cmd.add_argument("--fixed", default="0", help="fixed charge USD per period")
    cmd.add_argument("--reception-per-m3", default="0", help="USD per m3")
    cmd.add_argument("--volume-per-m3", default="0", help="USD per m3")
    cmd.add_argument("--bod-per-kg", default="0", help="USD per kg BOD5")
    cmd.add_argument("--ss-per-kg", default="0", help="USD per kg suspended solids")
    cmd.add_argument("--reference-bod-mg-l", type=float, default=300.0)
    cmd.add_argument("--reference-ss-mg-l", type=float, default=400.0)
    cmd.add_argument("--exceedance-surcharge-pct", type=float, default=0.0)
    cmd = leaf(g, "tariff", "consent_tariff", "show the consent charging tariff")
    cmd.add_argument("consent")
    cmd = leaf(g, "charge-estimate", "consent_charge_estimate", "estimate a period charge")
    cmd.add_argument("consent")
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd = code_leaf(leaf, g, "charge-create", "consent_charge_create", "persist a draft charge")
    cmd.add_argument("--consent", required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd = leaf(g, "charges", "consent_charges", "list consent charges")
    cmd.add_argument("--consent")
    status_filter(cmd, specs.CHARGE_STATUSES)
    cmd = code_leaf(leaf, g, "charge-invoice", "consent_charge_invoice", "invoice a draft charge")
    cmd.add_argument("--invoice", required=True)
    code_leaf(leaf, g, "charge-void", "consent_charge_void", "void a draft charge")
    cmd = leaf(g, "charge-summary", "consent_charge_summary", "charge totals by status")
    cmd.add_argument("--customer")

    g = group("purchase-order", "chemical purchase orders")
    cmd = code_leaf(leaf, g, "create", "po_create", "create a purchase order")
    plant_arg(cmd, required=True)
    cmd.add_argument("--supplier", required=True)
    cmd.add_argument(
        "--line",
        action="append",
        required=True,
        help="'CHEMICAL|quantity|unit-cost-usd', repeatable",
    )
    cmd.add_argument("--expected-on")
    cmd = leaf(g, "list", "po_list", "list purchase orders")
    plant_arg(cmd)
    status_filter(cmd, specs.PURCHASE_ORDER_STATUSES)
    code_leaf(leaf, g, "show", "po_show", "show a purchase order")
    cmd = code_leaf(leaf, g, "transition", "po_transition", "move a purchase order")
    status_arg(cmd, specs.PURCHASE_ORDER_STATUSES)
    cmd.add_argument("--on-date")
    cmd = code_leaf(leaf, g, "receive", "po_receive", "receive a line into stock")
    cmd.add_argument("--line", type=int, required=True)
    cmd.add_argument("--quantity", type=float, required=True)
    cmd.add_argument("--on-date")
    cmd = leaf(g, "late", "po_late", "orders past expected date")
    cmd.add_argument("--as-of")

    g = group("tanker", "tanker scheduling for sludge and chemicals")
    cmd = code_leaf(leaf, g, "add", "tanker_add", "register a tanker")
    cmd.add_argument("name")
    cmd.add_argument("--capacity-m3", type=float, required=True)
    cmd.add_argument("--compartments", type=int, default=1)
    plant_arg(cmd)
    cmd = leaf(g, "list", "tanker_list", "list tankers")
    status_filter(cmd, specs.TANKER_STATUSES)
    cmd = code_leaf(leaf, g, "status", "tanker_status", "change tanker status")
    status_arg(cmd, specs.TANKER_STATUSES)
    cmd = code_leaf(leaf, g, "schedule", "tanker_schedule", "schedule a tanker job")
    cmd.add_argument("--tanker", required=True)
    plant_arg(cmd, required=True)
    cmd.add_argument("--kind", required=True, choices=specs.TANKER_JOB_KINDS)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--volume-m3", type=float, required=True)
    cmd.add_argument("--window-start", default="08:00")
    cmd.add_argument("--window-end", default="16:00")
    cmd.add_argument("--batch")
    cmd.add_argument("--chemical")
    cmd.add_argument("--destination", default="")
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "jobs", "tanker_jobs", "list tanker jobs")
    cmd.add_argument("--tanker")
    plant_arg(cmd)
    status_filter(cmd, specs.TANKER_JOB_STATUSES)
    cmd.add_argument("--on-date")
    cmd = code_leaf(leaf, g, "transition", "tanker_transition", "move a tanker job")
    status_arg(cmd, specs.TANKER_JOB_STATUSES)
    cmd.add_argument("--actual-volume-m3", type=float)
    cmd.add_argument("--completed-on")
    cmd = leaf(g, "day-plan", "tanker_day_plan", "booked load per tanker for a day")
    cmd.add_argument("--on-date", required=True)
    cmd = leaf(g, "summary", "tanker_summary", "volumes moved and overdue jobs")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd.add_argument("--as-of")

    g = group("landbank", "sludge landbank fields and nutrient loading")
    cmd = code_leaf(leaf, g, "field-add", "landbank_field_add", "register a landbank field")
    cmd.add_argument("name")
    cmd.add_argument("--area-ha", type=float, required=True)
    cmd.add_argument("--nitrogen-limit-kg-ha", type=float, default=250.0)
    cmd.add_argument("--phosphorus-limit-kg-ha", type=float, default=80.0)
    cmd = leaf(g, "fields", "landbank_fields", "list landbank fields")
    status_filter(cmd, specs.FIELD_STATUSES)
    cmd = code_leaf(leaf, g, "field-status", "landbank_field_status", "change field status")
    status_arg(cmd, specs.FIELD_STATUSES)
    cmd = code_leaf(leaf, g, "apply", "landbank_apply", "spread a sludge batch on a field")
    cmd.add_argument("--field", required=True)
    cmd.add_argument("--batch", required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--dry-tonnes", type=float)
    cmd.add_argument("--nitrogen-pct", type=float, default=4.0)
    cmd.add_argument("--phosphorus-pct", type=float, default=2.0)
    cmd = leaf(g, "applications", "landbank_applications", "list field applications")
    cmd.add_argument("--field")
    cmd = leaf(g, "summary", "landbank_summary", "rolling nutrient loading and headroom")
    cmd.add_argument("--as-of")

    g = group("screenings", "screenings, grit and scum loads")
    cmd = code_leaf(leaf, g, "record", "screenings_record", "log a screenings or grit load")
    plant_arg(cmd, required=True)
    cmd.add_argument("--kind", required=True, choices=specs.SCREENINGS_KINDS)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--wet-tonnes", type=float, required=True)
    cmd.add_argument("--washed", action="store_true")
    cmd.add_argument("--destination", default="")
    cmd.add_argument("--cost")
    cmd = leaf(g, "list", "screenings_list", "list screenings loads")
    plant_arg(cmd)
    cmd.add_argument("--kind", choices=specs.SCREENINGS_KINDS)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "screenings_summary", "mass per megalitre and disposal cost")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd = leaf(g, "trend", "screenings_trend", "monthly screenings mass by kind")
    plant_arg(cmd, required=True)

    g = group("septage", "septage receiving")
    cmd = code_leaf(leaf, g, "receive", "septage_receive", "log a septage load")
    plant_arg(cmd, required=True)
    cmd.add_argument("--haulier", required=True)
    cmd.add_argument("--source", required=True, choices=specs.SEPTAGE_SOURCES)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--volume-m3", type=float, required=True)
    cmd.add_argument("--bod-mg-l", type=float)
    cmd.add_argument("--charge")
    cmd = leaf(g, "list", "septage_list", "list septage loads")
    plant_arg(cmd)
    cmd.add_argument("--haulier")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "septage_summary", "received load, revenue and peak day")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
