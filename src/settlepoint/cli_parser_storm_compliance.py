"""Argument definitions for storm overflow compliance returns."""

from __future__ import annotations

from typing import Any

from settlepoint import (
    storm_compliance,
    storm_compliance_workflow,
    storm_investigations,
    storm_periods,
)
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
    CommandGroup,
    command,
    register_group,
)

_PLANT_PERIOD = (PLANT_REQUIRED, SINCE_REQUIRED, UNTIL_REQUIRED)

_STORM_COMPLIANCE = CommandGroup(
    "storm-compliance",
    "storm overflow compliance returns",
    command(
        "target-add",
        "state a catchment target",
        CODE,
        Arg("--catchment", True),
        Arg("--effective-from", True),
        "--effective-to",
        Arg("--max-spills", int, True),
        Arg("--max-duration-hours", float, True),
        Arg("--max-dry-spills", 0),
    ),
    command("target-list", "list catchment targets", "--catchment", PLANT),
    command("target-show", "show a catchment target", CODE),
    command(
        "monitor-record",
        "record a monitor day",
        Arg("--catchment", True),
        Arg("--read-on", True),
        Arg("--rainfall-mm", float, True),
        Arg("--uptime-pct", float, True),
        Arg("--gauge-status", storm_compliance.GAUGE_STATUSES, "ok"),
    ),
    command("monitor-list", "list monitor days", "--catchment", PLANT, SINCE, UNTIL),
    command(
        "period-add",
        "open a return period",
        CODE,
        PLANT_REQUIRED,
        Arg("--kind", storm_periods.PERIOD_KINDS, True),
        Arg("--period-start", True),
        Arg("--period-end", True),
        Arg("--due-on", True),
        Arg("--note", ""),
        "--supersedes",
    ),
    command(
        "period-list",
        "list return periods",
        PLANT,
        Arg("--status", storm_periods.PERIOD_STATUSES),
        Arg("--kind", storm_periods.PERIOD_KINDS),
    ),
    command("period-show", "show a return period", CODE),
    command("period-freeze", "freeze return snapshots", CODE),
    command(
        "check-set",
        "record a preparation check",
        CODE,
        Arg("--check", storm_compliance_workflow.CHECK_KEYS, True),
        Arg("--status", storm_compliance_workflow.CHECK_STATUSES, True),
        "--checked-on",
        Arg("--note", ""),
    ),
    command("period-sign-off", "sign off a return", CODE, "--signed-off-on"),
    command("period-submit", "submit a return", CODE, "--submitted-on"),
    command("period-supersede", "supersede a return", CODE, Arg("--note", "")),
    command(
        "investigation-open",
        "open a dry-spill case",
        CODE,
        Arg("--overflow", True),
        Arg("--opened-on", True),
        Arg("--due-on", True),
        Arg("--owner", ""),
    ),
    command(
        "investigation-list",
        "list dry-spill cases",
        Arg("--status", storm_investigations.STATUSES),
        "--catchment",
        AS_OF,
    ),
    command("investigation-show", "show a dry-spill case", CODE, AS_OF),
    command(
        "investigation-status",
        "move a dry-spill case",
        CODE,
        Arg("status", storm_investigations.STATUSES),
        Arg("--root-cause", storm_investigations.ROOT_CAUSES),
        "--finding",
        "--owner",
        "--closed-on",
    ),
    command(
        "classification",
        "classify one catchment",
        Arg("--catchment", True),
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    command("rainfall-adjusted", "spills per 100mm of rain", *_PLANT_PERIOD),
    command("completeness", "score return completeness", CODE),
    command("dry-spills", "dry spills and investigations", *_PLANT_PERIOD),
    command("watchlist", "compliance watchlist", *_PLANT_PERIOD, AS_OF),
    command("summary", "plant compliance summary", *_PLANT_PERIOD),
    command("trend", "monthly compliance trend", PLANT_REQUIRED),
    command("compare", "rank plants rainfall-adjusted", SINCE_REQUIRED, UNTIL_REQUIRED),
    command("catchment-compare", "rank catchments of a plant", *_PLANT_PERIOD),
    command("year-on-year", "year against previous year", PLANT_REQUIRED, Arg("--year", int, True)),
    handler_prefix="storm",
)


def register_storm_compliance(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _STORM_COMPLIANCE)
