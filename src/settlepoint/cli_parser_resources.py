"""Argument definitions for plant-resource commands.

Covers sludge batches and their disposal lifecycle, energy meters and
daily readings, and trade-effluent consents. Tariffs are decimal USD
per unit; the domain stores them exactly as milli-cents.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf
from settlepoint.cli_parser_spec import (
    AS_OF,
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


_PURCHASE_ORDER = CommandGroup(
    "purchase-order",
    "chemical purchase orders",
    Command(
        "create",
        "po_create",
        "create a purchase order",
        CODE,
        PLANT_REQUIRED,
        Arg("--supplier", True),
        Arg("--line", list, True, help_text="'CHEMICAL|quantity|unit-cost-usd', repeatable"),
        "--expected-on",
    ),
    Command(
        "list",
        "po_list",
        "list purchase orders",
        PLANT,
        Arg("--status", specs.PURCHASE_ORDER_STATUSES),
    ),
    Command("show", "po_show", "show a purchase order", CODE),
    Command(
        "transition",
        "po_transition",
        "move a purchase order",
        CODE,
        Arg("status", specs.PURCHASE_ORDER_STATUSES),
        "--on-date",
    ),
    Command(
        "receive",
        "po_receive",
        "receive a line into stock",
        CODE,
        Arg("--line", int, True),
        Arg("--quantity", float, True),
        "--on-date",
    ),
    Command("late", "po_late", "orders past expected date", AS_OF),
)

_TANKER = CommandGroup(
    "tanker",
    "tanker scheduling for sludge and chemicals",
    Command(
        "add",
        "tanker_add",
        "register a tanker",
        CODE,
        "name",
        Arg("--capacity-m3", float, True),
        Arg("--compartments", 1),
        PLANT,
    ),
    Command("list", "tanker_list", "list tankers", Arg("--status", specs.TANKER_STATUSES)),
    Command(
        "status",
        "tanker_status",
        "change tanker status",
        CODE,
        Arg("status", specs.TANKER_STATUSES),
    ),
    Command(
        "schedule",
        "tanker_schedule",
        "schedule a tanker job",
        CODE,
        Arg("--tanker", True),
        PLANT_REQUIRED,
        Arg("--kind", specs.TANKER_JOB_KINDS, True),
        Arg("--on-date", True),
        Arg("--volume-m3", float, True),
        Arg("--window-start", "08:00"),
        Arg("--window-end", "16:00"),
        "--batch",
        "--chemical",
        Arg("--destination", ""),
        Arg("--note", ""),
    ),
    Command(
        "jobs",
        "tanker_jobs",
        "list tanker jobs",
        "--tanker",
        PLANT,
        Arg("--status", specs.TANKER_JOB_STATUSES),
        "--on-date",
    ),
    Command(
        "transition",
        "tanker_transition",
        "move a tanker job",
        CODE,
        Arg("status", specs.TANKER_JOB_STATUSES),
        Arg("--actual-volume-m3", float),
        "--completed-on",
    ),
    Command(
        "day-plan", "tanker_day_plan", "booked load per tanker for a day", Arg("--on-date", True)
    ),
    Command("summary", "tanker_summary", "volumes moved and overdue jobs", SINCE, UNTIL, AS_OF),
)


_LANDBANK = CommandGroup(
    "landbank",
    "sludge landbank fields and nutrient loading",
    Command(
        "field-add",
        "landbank_field_add",
        "register a landbank field",
        CODE,
        "name",
        Arg("--area-ha", float, True),
        Arg("--nitrogen-limit-kg-ha", 250.0),
        Arg("--phosphorus-limit-kg-ha", 80.0),
    ),
    Command(
        "fields", "landbank_fields", "list landbank fields", Arg("--status", specs.FIELD_STATUSES)
    ),
    Command(
        "field-status",
        "landbank_field_status",
        "change field status",
        CODE,
        Arg("status", specs.FIELD_STATUSES),
    ),
    Command(
        "apply",
        "landbank_apply",
        "spread a sludge batch on a field",
        CODE,
        Arg("--field", True),
        Arg("--batch", True),
        Arg("--on-date", True),
        Arg("--dry-tonnes", float),
        Arg("--nitrogen-pct", 4.0),
        Arg("--phosphorus-pct", 2.0),
    ),
    Command("applications", "landbank_applications", "list field applications", "--field"),
    Command("summary", "landbank_summary", "rolling nutrient loading and headroom", AS_OF),
)

_SCREENINGS = CommandGroup(
    "screenings",
    "screenings, grit and scum loads",
    Command(
        "record",
        "screenings_record",
        "log a screenings or grit load",
        CODE,
        PLANT_REQUIRED,
        Arg("--kind", specs.SCREENINGS_KINDS, True),
        Arg("--on-date", True),
        Arg("--wet-tonnes", float, True),
        Arg("--washed", bool),
        Arg("--destination", ""),
        "--cost",
    ),
    Command(
        "list",
        "screenings_list",
        "list screenings loads",
        PLANT,
        Arg("--kind", specs.SCREENINGS_KINDS),
        SINCE,
        UNTIL,
    ),
    Command(
        "summary",
        "screenings_summary",
        "mass per megalitre and disposal cost",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    Command("trend", "screenings_trend", "monthly screenings mass by kind", PLANT_REQUIRED),
)

_SEPTAGE = CommandGroup(
    "septage",
    "septage receiving",
    Command(
        "receive",
        "septage_receive",
        "log a septage load",
        CODE,
        PLANT_REQUIRED,
        Arg("--haulier", True),
        Arg("--source", specs.SEPTAGE_SOURCES, True),
        Arg("--on-date", True),
        Arg("--volume-m3", float, True),
        Arg("--bod-mg-l", float),
        "--charge",
    ),
    Command("list", "septage_list", "list septage loads", PLANT, "--haulier", SINCE, UNTIL),
    Command(
        "summary",
        "septage_summary",
        "received load, revenue and peak day",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
)


def register_resources(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _SLUDGE)
    register_group(leaf, group, _MANIFEST)
    register_group(leaf, group, _ENERGY)
    register_group(leaf, group, _CONSENT)
    register_group(leaf, group, _PURCHASE_ORDER)
    register_group(leaf, group, _TANKER)
    register_group(leaf, group, _LANDBANK)
    register_group(leaf, group, _SCREENINGS)
    register_group(leaf, group, _SEPTAGE)
