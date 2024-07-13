"""Argument definitions for liquid treatment-train commands.

Membrane, clarifier, tertiary filter and primary settlement
commands register here; ``cli_parser_process`` calls each group
at its place in the overall process command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg
from settlepoint.cli_parser_spec import (
    CODE,
    PLANT,
    PLANT_REQUIRED,
    SINCE,
    UNTIL,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

MEMBRANE = CommandGroup(
    "membrane",
    "membrane and tertiary treatment",
    Command(
        "add",
        "membrane_add",
        "add a membrane train",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--membrane-area-m2", float, True),
        Arg("--design-flux-lmh", float, True),
        Arg("--max-tmp-kpa", float, True),
    ),
    Command(
        "list",
        "membrane_list",
        "list membrane trains",
        PLANT,
        Arg("--status", specs.MEMBRANE_TRAIN_STATUSES),
    ),
    Command("show", "membrane_show", "show a membrane train", CODE),
    Command(
        "status",
        "membrane_status",
        "change train status",
        CODE,
        Arg("status", specs.MEMBRANE_TRAIN_STATUSES),
    ),
    Command(
        "record",
        "membrane_record",
        "record a production day",
        CODE,
        Arg("--on-date", True),
        Arg("--permeate-m3", float, True),
        Arg("--feed-m3", float, True),
        Arg("--tmp-kpa", float, True),
        Arg("--temperature-c", 20.0),
        Arg("--run-hours", 24.0),
        Arg("--turbidity-ntu", float),
    ),
    Command("readings", "membrane_readings", "list production days", CODE, SINCE, UNTIL),
    Command(
        "clean",
        "membrane_clean",
        "record a membrane clean",
        CODE,
        "train",
        Arg("--cleaned-on", True),
        "clean_kind",
        Arg("--chemical", ""),
        Arg("--permeability-before", float),
        Arg("--permeability-after", float),
        Arg("--downtime-hours", 0.0),
    ),
    Command("cleans", "membrane_cleans", "list membrane cleans", "--train"),
    Command("summary", "membrane_summary", "production and permeability", CODE, SINCE, UNTIL),
    Command(
        "fouling",
        "membrane_fouling",
        "cleaning threshold projection",
        CODE,
        Arg("--clean-threshold", float, True),
    ),
    Command("compare", "membrane_compare", "rank trains by permeability", PLANT_REQUIRED),
    Command(
        "capacity",
        "membrane_capacity",
        "design capacity vs requirement",
        PLANT_REQUIRED,
        Arg("--required-m3d", float, True),
    ),
)


def register_membrane(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, MEMBRANE)


def register_clarifier(leaf: Leaf, group: Group) -> None:
    g = group("clarifier", "secondary clarifier loading")
    cmd = code_leaf(leaf, g, "add", "clarifier_add", "add a clarifier")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--surface-area-m2", type=float, required=True)
    cmd.add_argument("--depth-m", type=float)
    cmd.add_argument("--max-sor-m-h", type=float, default=1.5)
    cmd.add_argument("--max-solids-loading-kg-m2-h", type=float, default=6.0)
    cmd = leaf(g, "list", "clarifier_list", "list clarifiers")
    plant_arg(cmd)
    cmd.add_argument("--status")
    code_leaf(leaf, g, "show", "clarifier_show", "show a clarifier")
    cmd = code_leaf(leaf, g, "status", "clarifier_status", "change clarifier status")
    cmd.add_argument("status")
    cmd = code_leaf(leaf, g, "record", "clarifier_record", "record a clarifier day")
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--flow-m3d", type=float, required=True)
    cmd.add_argument("--mlss-mg-l", type=float, required=True)
    cmd.add_argument("--ras-flow-m3d", type=float, default=0.0)
    cmd.add_argument("--blanket-depth-m", type=float)
    cmd.add_argument("--effluent-tss-mg-l", type=float)
    cmd.add_argument("--scraper-run-hours", type=float)
    cmd = code_leaf(leaf, g, "readings", "clarifier_readings", "list clarifier days")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = code_leaf(leaf, g, "summary", "clarifier_summary", "loading and problem days")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "capacity", "clarifier_capacity", "hydraulic capacity vs peak flow")
    plant_arg(cmd, required=True)
    cmd.add_argument("--peak-flow-m3d", type=float, required=True)


def register_filter(leaf: Leaf, group: Group) -> None:
    g = group("filter", "tertiary filtration")
    cmd = code_leaf(leaf, g, "add", "filter_add", "add a tertiary filter")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--media-area-m2", type=float, required=True)
    cmd.add_argument("--kind", default="sand")
    cmd.add_argument("--max-filtration-rate-m-h", type=float, default=10.0)
    cmd.add_argument("--max-headloss-m", type=float, default=2.5)
    cmd.add_argument("--target-tss-mg-l", type=float, default=10.0)
    cmd = leaf(g, "list", "filter_list", "list tertiary filters")
    plant_arg(cmd)
    cmd.add_argument("--status")
    code_leaf(leaf, g, "show", "filter_show", "show a tertiary filter")
    cmd = code_leaf(leaf, g, "status", "filter_status", "change filter status")
    cmd.add_argument("status")
    cmd = code_leaf(leaf, g, "record", "filter_record", "record a filter day")
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--flow-m3d", type=float, required=True)
    cmd.add_argument("--influent-tss-mg-l", type=float)
    cmd.add_argument("--effluent-tss-mg-l", type=float)
    cmd.add_argument("--headloss-m", type=float)
    cmd.add_argument("--turbidity-ntu", type=float)
    cmd.add_argument("--run-hours", type=float)
    cmd = code_leaf(leaf, g, "readings", "filter_readings", "list filter days")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = code_leaf(leaf, g, "backwash", "filter_backwash", "record a backwash")
    cmd.add_argument("filter")
    cmd.add_argument("--washed-at", required=True)
    cmd.add_argument("--duration-min", type=float, required=True)
    cmd.add_argument("--water-used-m3", type=float, required=True)
    cmd.add_argument("--headloss-before-m", type=float)
    cmd.add_argument("--headloss-after-m", type=float)
    code_leaf(leaf, g, "backwashes", "filter_backwashes", "list backwashes")
    cmd = code_leaf(leaf, g, "summary", "filter_summary", "removal and washwater share")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    code_leaf(leaf, g, "trend", "filter_trend", "monthly filter performance")
    cmd = leaf(g, "capacity", "filter_capacity", "hydraulic capacity vs peak flow")
    plant_arg(cmd, required=True)
    cmd.add_argument("--peak-flow-m3d", type=float, required=True)


def register_primary(leaf: Leaf, group: Group) -> None:
    g = group("primary", "primary settlement tanks")
    cmd = code_leaf(leaf, g, "add", "primary_add", "add a primary tank")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--surface-area-m2", type=float, required=True)
    cmd.add_argument("--volume-m3", type=float)
    cmd.add_argument("--max-sor-m-h", type=float, default=2.0)
    cmd.add_argument("--min-tss-removal-pct", type=float, default=50.0)
    cmd = leaf(g, "list", "primary_list", "list primary tanks")
    plant_arg(cmd)
    cmd.add_argument("--status")
    code_leaf(leaf, g, "show", "primary_show", "show a primary tank")
    cmd = code_leaf(leaf, g, "status", "primary_status", "change tank status")
    cmd.add_argument("status")
    cmd = code_leaf(leaf, g, "record", "primary_record", "record a primary tank day")
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--flow-m3d", type=float, required=True)
    cmd.add_argument("--influent-tss-mg-l", type=float)
    cmd.add_argument("--effluent-tss-mg-l", type=float)
    cmd.add_argument("--influent-bod-mg-l", type=float)
    cmd.add_argument("--effluent-bod-mg-l", type=float)
    cmd.add_argument("--sludge-withdrawn-m3", type=float, default=0.0)
    cmd.add_argument("--sludge-solids-pct", type=float)
    cmd.add_argument("--blanket-depth-m", type=float)
    cmd = code_leaf(leaf, g, "readings", "primary_readings", "list primary days")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = code_leaf(leaf, g, "summary", "primary_summary", "removal and solids balance")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "capacity", "primary_capacity", "hydraulic capacity vs peak flow")
    plant_arg(cmd, required=True)
    cmd.add_argument("--peak-flow-m3d", type=float, required=True)
