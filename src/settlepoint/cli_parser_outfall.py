"""Argument definitions for outfall and diffuser management."""

from __future__ import annotations

from typing import Any

from settlepoint import outfall, outfall_plume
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

_OUTFALL = CommandGroup(
    "outfall",
    "outfall and diffuser management",
    command(
        "add",
        "register an outfall",
        CODE,
        PLANT_REQUIRED,
        Arg("--name", True),
        Arg("--receiving-water", True),
        Arg("--water-kind", outfall.WATER_KINDS, True),
        Arg("--consent-ref", True),
        Arg("--diffuser-ports", int, True),
        Arg("--port-diameter-mm", float, True),
        Arg("--depth-m", float, True),
        Arg("--min-dilution-factor", float, True),
        Arg("--offshore-length-m", 0.0),
        Arg("--min-port-availability-pct", 80.0),
        Arg("--inspection-interval-days", 365),
    ),
    command("list", "list outfalls", PLANT, Arg("--status", outfall.OUTFALL_STATUSES)),
    command("show", "show an outfall", CODE),
    command("status", "change outfall status", CODE, Arg("status", outfall.OUTFALL_STATUSES)),
    command(
        "consent",
        "restate consent reference and floors",
        CODE,
        Arg("--consent-ref", True),
        Arg("--min-dilution-factor", float, True),
        Arg("--min-port-availability-pct", float, True),
    ),
    command(
        "inspection-add",
        "record a diffuser port inspection",
        CODE,
        Arg("--outfall", True),
        Arg("--inspected-on", True),
        Arg("--method", outfall.INSPECTION_METHODS, True),
        Arg("--inspector", True),
        Arg("--ports-inspected", int, True),
        Arg("--ports-blocked", int, True),
        Arg("--ports-damaged", 0),
        Arg("--max-blockage-pct", 0.0),
        Arg("--finding", ""),
    ),
    command("inspection-list", "list diffuser inspections", "--outfall", PLANT, SINCE, UNTIL),
    command("inspection-show", "show a diffuser inspection", CODE),
    command(
        "plume-add",
        "record a plume dilution observation",
        CODE,
        Arg("--outfall", True),
        Arg("--observed-on", True),
        Arg("--tide-state", outfall_plume.TIDE_STATES, True),
        Arg("--method", outfall_plume.PLUME_METHODS, True),
        Arg("--measured-dilution", float, True),
        Arg("--effluent-flow-m3d", 0.0),
        Arg("--current-speed-m-s", 0.0),
        Arg("--mixing-zone-distance-m", 0.0),
    ),
    command(
        "plume-list",
        "list plume observations",
        "--outfall",
        PLANT,
        Arg("--tide-state", outfall_plume.TIDE_STATES),
        SINCE,
        UNTIL,
    ),
    command("plume-show", "show a plume observation", CODE),
    command("compliance", "outfall consent compliance verdict", CODE, AS_OF),
    command(
        "summary",
        "outfall dilution and availability summary",
        PLANT_REQUIRED,
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
    command("trend", "monthly outfall trend", PLANT_REQUIRED),
    command("compare", "rank plants by dilution ratio", SINCE_REQUIRED, UNTIL_REQUIRED),
    command("watchlist", "outfalls needing attention", AS_OF),
    command("due", "outfalls due a diffuser inspection", PLANT, AS_OF, Arg("--within-days", 30)),
)


def register_outfall(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _OUTFALL)
