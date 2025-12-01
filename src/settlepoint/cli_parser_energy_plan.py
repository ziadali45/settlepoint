"""Argument definitions for CHP dispatch and heat-recovery planning."""

from __future__ import annotations

from typing import Any

from settlepoint import dispatch, heat_recovery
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
    CommandGroup,
    command,
    register_group,
)

_DISPATCH = CommandGroup(
    "dispatch",
    "CHP unit dispatch planning",
    command(
        "unit-add",
        "register a CHP unit",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--capacity-kw", float, True),
        Arg("--min-load-pct", 50.0),
        Arg("--min-run-hours", 2),
        Arg("--start-cost", "0"),
        Arg("--heat-ratio", 1.1),
    ),
    command(
        "unit-curve",
        "set a unit efficiency curve",
        CODE,
        Arg("--points", str, True, help_text="load:efficiency pairs, e.g. 50:30,75:36,100:40"),
    ),
    command("unit-list", "list CHP units", PLANT, Arg("--status", dispatch.UNIT_STATUSES)),
    command("unit-show", "show a CHP unit", CODE),
    command("unit-status", "change a CHP unit status", CODE, Arg("status", dispatch.UNIT_STATUSES)),
    command(
        "plan",
        "plan a day of CHP dispatch",
        CODE,
        PLANT_REQUIRED,
        Arg("--on-date", True),
        Arg("--gas-m3", float, True),
        Arg("--methane-pct", float, True),
        Arg("--heat-demand-kwh", float, True),
        Arg("--site-demand-kwh", float, True),
        Arg("--import-price", str, True, help_text="USD per kWh"),
        Arg("--export-price", str, True, help_text="USD per kWh"),
        Arg("--heat-value", str, True, help_text="USD per kWh of useful heat"),
        Arg("--peak-import-price", help_text="USD per kWh in the peak window"),
        Arg("--peak-start-hour", int),
        Arg("--peak-end-hour", int),
    ),
    command("plan-show", "show a dispatch plan", CODE),
    command("plan-list", "list dispatch plans", PLANT, SINCE, UNTIL),
    command(
        "actual",
        "record actuals against a plan",
        CODE,
        Arg("--gas-m3", float, True),
        Arg("--electricity-kwh", float, True),
        Arg("--heat-kwh", float, True),
        Arg("--import-kwh", float, True),
        Arg("--export-kwh", float, True),
        Arg("--starts", int, True),
        Arg("--start-cost", "0"),
    ),
    command("variance", "plan versus actual variance", CODE),
    command(
        "summary",
        "dispatch plans and actual coverage",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    command("compare", "rank plants by net value per m3", SINCE_REQUIRED, UNTIL_REQUIRED),
)

_HEAT = CommandGroup(
    "heat",
    "digester heat recovery planning",
    command(
        "source-add",
        "register a heat source",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--kind", heat_recovery.SOURCE_KINDS, True),
        Arg("--capacity-kw", float, True),
        Arg("--recovery-efficiency-pct", float, True),
    ),
    command(
        "source-list", "list heat sources", PLANT, Arg("--status", heat_recovery.SOURCE_STATUSES)
    ),
    command(
        "source-status",
        "change a heat source status",
        CODE,
        Arg("status", heat_recovery.SOURCE_STATUSES),
    ),
    command(
        "sink-add",
        "register a heat sink",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--kind", heat_recovery.SINK_KINDS, True),
        Arg("--demand-kw", float, True),
        Arg("--priority", 3),
    ),
    command("sink-list", "list heat sinks", PLANT, Arg("--status", heat_recovery.SINK_STATUSES)),
    command(
        "sink-status", "change a heat sink status", CODE, Arg("status", heat_recovery.SINK_STATUSES)
    ),
    command(
        "record",
        "record a daily heat balance",
        PLANT_REQUIRED,
        Arg("--on-date", True),
        Arg("--ambient-temp-c", float, True),
        Arg("--jacket-kwh", 0.0),
        Arg("--exhaust-kwh", 0.0),
        Arg("--effluent-kwh", 0.0),
        Arg("--sludge-demand-kwh", 0.0),
        Arg("--building-demand-kwh", 0.0),
        Arg("--other-demand-kwh", 0.0),
        Arg("--boiler-heat-kwh", 0.0),
        Arg("--boiler-efficiency-pct", 85.0),
    ),
    command("days", "list daily heat balances", PLANT, SINCE, UNTIL),
    command("summary", "heat recovery effectiveness summary", PLANT_REQUIRED, SINCE, UNTIL),
    command("trend", "monthly heat recovery effectiveness", PLANT_REQUIRED),
    command("compare", "rank plants by heat effectiveness", SINCE_REQUIRED, UNTIL_REQUIRED),
    command("capacity", "recoverable capacity versus sink demand", PLANT_REQUIRED),
    command(
        "cold-snap",
        "boiler need at a forecast temperature",
        PLANT_REQUIRED,
        Arg("--forecast-temp-c", float, True),
    ),
)


def register_energy_plan(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _DISPATCH)
    register_group(leaf, group, _HEAT)
