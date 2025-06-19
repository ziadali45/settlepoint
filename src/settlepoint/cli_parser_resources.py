"""Argument definitions for plant-resource commands.

Covers sludge batches and their disposal lifecycle, energy meters and
daily readings, and trade-effluent consents; logistics groups register
from ``cli_parser_logistics``. Tariffs are decimal USD per unit; the
domain stores them exactly as milli-cents.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_logistics import register_logistics
from settlepoint.cli_parser_ops import Group, Leaf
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


_CONSENT = CommandGroup(
    "consent",
    "trade-effluent consents",
    Command(
        "add",
        "consent_add",
        "grant a trade-effluent consent",
        CODE,
        Arg("--customer", True),
        PLANT_REQUIRED,
        Arg("--issued-on", True),
        Arg("--expires-on", True),
        Arg("--max-daily-flow-m3", float, True),
    ),
    Command(
        "list",
        "consent_list",
        "list trade-effluent consents",
        "--customer",
        PLANT,
        Arg("--status", specs.CONSENT_STATUSES),
    ),
    Command("show", "consent_show", "show a trade-effluent consent", CODE),
    Command(
        "status",
        "consent_status",
        "change consent status",
        CODE,
        Arg("status", specs.CONSENT_STATUSES),
    ),
    Command(
        "limit-add",
        "consent_limit_add",
        "add a consent strength limit",
        "consent",
        Arg("parameter", specs.PARAMETERS),
        Arg("limit_value", float),
        "unit",
    ),
    Command("limits", "consent_limits", "list consent strength limits", "consent"),
    Command(
        "discharge",
        "consent_discharge",
        "record a day's discharge",
        "consent",
        "date",
        Arg("flow_m3", float),
    ),
    Command(
        "discharges", "consent_discharges", "list recorded discharges", "consent", SINCE, UNTIL
    ),
    Command(
        "result-add",
        "consent_result_add",
        "add a sampled discharge result",
        "consent",
        "date",
        Arg("parameter", specs.PARAMETERS),
        Arg("value", float),
        "unit",
    ),
    Command(
        "compliance", "consent_compliance", "check consent compliance", "consent", SINCE, UNTIL
    ),
    Command(
        "tariff-set",
        "consent_tariff_set",
        "set the consent charging tariff",
        "consent",
        Arg("--fixed", "0", help_text="fixed charge USD per period"),
        Arg("--reception-per-m3", "0", help_text="USD per m3"),
        Arg("--volume-per-m3", "0", help_text="USD per m3"),
        Arg("--bod-per-kg", "0", help_text="USD per kg BOD5"),
        Arg("--ss-per-kg", "0", help_text="USD per kg suspended solids"),
        Arg("--reference-bod-mg-l", 300.0),
        Arg("--reference-ss-mg-l", 400.0),
        Arg("--exceedance-surcharge-pct", 0.0),
    ),
    Command("tariff", "consent_tariff", "show the consent charging tariff", "consent"),
    Command(
        "charge-estimate",
        "consent_charge_estimate",
        "estimate a period charge",
        "consent",
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command(
        "charge-create",
        "consent_charge_create",
        "persist a draft charge",
        CODE,
        Arg("--consent", True),
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command(
        "charges",
        "consent_charges",
        "list consent charges",
        "--consent",
        Arg("--status", specs.CHARGE_STATUSES),
    ),
    Command(
        "charge-invoice",
        "consent_charge_invoice",
        "invoice a draft charge",
        CODE,
        Arg("--invoice", True),
    ),
    Command("charge-void", "consent_charge_void", "void a draft charge", CODE),
    Command("charge-summary", "consent_charge_summary", "charge totals by status", "--customer"),
)


def register_resources(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _SLUDGE)
    register_group(leaf, group, _MANIFEST)
    register_group(leaf, group, _ENERGY)
    register_group(leaf, group, _CONSENT)
    register_logistics(leaf, group)
