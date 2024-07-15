"""Argument definitions for solids-handling commands.

Sludge age, thickening, grit and return-liquor commands register
here; ``cli_parser_process`` calls each group at its place in
the overall process command order.
"""

from __future__ import annotations

from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg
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

SLUDGE_AGE = CommandGroup(
    "sludge-age",
    "sludge age, MLSS and wasting control",
    Command(
        "record",
        "sludge_age_record",
        "record a sludge age day",
        PLANT_REQUIRED,
        Arg("--on-date", True),
        Arg("--basin-volume-m3", float, True),
        Arg("--mlss-mg-l", float, True),
        Arg("--waste-flow-m3d", float, True),
        Arg("--effluent-flow-m3d", float, True),
        Arg("--mlvss-mg-l", float),
        Arg("--waste-solids-mg-l", float),
        Arg("--effluent-tss-mg-l", float),
        Arg("--influent-bod-kg", float),
        Arg("--ras-flow-m3d", float),
        Arg("--ras-solids-mg-l", float),
        Arg("--svi-ml-g", float),
        Arg("--temperature-c", 15.0),
    ),
    Command("readings", "sludge_age_readings", "list sludge age days", PLANT, SINCE, UNTIL),
    Command(
        "summary", "sludge_age_summary", "mean SRT and problem days", PLANT_REQUIRED, SINCE, UNTIL
    ),
    Command("trend", "sludge_age_trend", "monthly SRT and MLSS", PLANT_REQUIRED),
    Command(
        "wasting-plan",
        "sludge_age_wasting_plan",
        "waste flow for target SRT",
        PLANT_REQUIRED,
        Arg("--target-srt-days", float, True),
    ),
    Command(
        "compare", "sludge_age_compare", "rank plants by mean SRT", SINCE_REQUIRED, UNTIL_REQUIRED
    ),
)


def register_sludge_age(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, SLUDGE_AGE)


THICKENER = CommandGroup(
    "thickener",
    "sludge thickening",
    Command(
        "add",
        "thickener_add",
        "add a thickener",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--kind", "gravity"),
        Arg("--surface-area-m2", float),
        Arg("--max-solids-loading-kg-m2-d", float),
        Arg("--target-thickened-pct", 5.0),
    ),
    Command("list", "thickener_list", "list thickeners", PLANT, "--status"),
    Command("show", "thickener_show", "show a thickener", CODE),
    Command("status", "thickener_status", "change thickener status", CODE, "status"),
    Command(
        "record",
        "thickener_record",
        "record a thickener day",
        CODE,
        Arg("--on-date", True),
        Arg("--feed-flow-m3d", float, True),
        Arg("--feed-solids-pct", float, True),
        Arg("--thickened-flow-m3d", float),
        Arg("--thickened-solids-pct", float),
        Arg("--supernatant-tss-mg-l", float),
        Arg("--polymer-kg", 0.0),
        Arg("--run-hours", float),
    ),
    Command("readings", "thickener_readings", "list thickener days", CODE, SINCE, UNTIL),
    Command("summary", "thickener_summary", "capture and polymer use", CODE, SINCE, UNTIL),
    Command("trend", "thickener_trend", "monthly thickening performance", CODE),
)


def register_thickener(leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, THICKENER)


def register_grit(leaf: Leaf, group: Group) -> None:
    g = group("grit", "grit channels, classifiers and washers")
    cmd = code_leaf(leaf, g, "add", "grit_add", "add a grit unit")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("kind")
    cmd.add_argument("--design-flow-m3d", type=float, required=True)
    cmd = leaf(g, "list", "grit_list", "list grit units")
    plant_arg(cmd)
    cmd.add_argument("--status")
    code_leaf(leaf, g, "show", "grit_show", "show a grit unit")
    cmd = code_leaf(leaf, g, "status", "grit_status", "change grit unit status")
    cmd.add_argument("status")
    cmd = code_leaf(leaf, g, "record", "grit_record", "record a grit day")
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--flow-m3d", type=float, required=True)
    cmd.add_argument("--grit-captured-kg", type=float, required=True)
    cmd.add_argument("--volatile-pct", type=float, required=True)
    cmd.add_argument("--washwater-m3", type=float, default=0.0)
    cmd.add_argument("--run-hours", type=float, default=0.0)
    cmd = code_leaf(leaf, g, "readings", "grit_readings", "list grit days")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = code_leaf(leaf, g, "removal-add", "grit_removal_add", "record a grit removal")
    cmd.add_argument("unit")
    cmd.add_argument("--removed-on", required=True)
    cmd.add_argument("--wet-tonnes", type=float, required=True)
    cmd.add_argument("--disposal-route", default="")
    cmd.add_argument("--cost", default="0")
    cmd = leaf(g, "removals", "grit_removals", "list grit removals")
    cmd.add_argument("--unit")
    cmd = code_leaf(leaf, g, "summary", "grit_summary", "capture and washing quality")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    code_leaf(leaf, g, "trend", "grit_trend", "monthly capture and volatile share")
    cmd = leaf(g, "compare", "grit_compare", "rank units by capture rate")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "capacity", "grit_capacity", "primary capacity vs peak flow")
    plant_arg(cmd, required=True)
    cmd.add_argument("--peak-flow-m3d", type=float, required=True)


def register_return_liquors(leaf: Leaf, group: Group) -> None:
    g = group("return-liquors", "return liquor ammonia load")
    cmd = leaf(g, "record", "return_liquors_record", "record a return liquor day")
    plant_arg(cmd, required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--centrate-flow-m3d", type=float, default=0.0)
    cmd.add_argument("--centrate-ammonia-mg-l", type=float)
    cmd.add_argument("--supernatant-flow-m3d", type=float, default=0.0)
    cmd.add_argument("--supernatant-ammonia-mg-l", type=float)
    cmd.add_argument("--thickener-liquor-flow-m3d", type=float, default=0.0)
    cmd.add_argument("--thickener-liquor-tss-mg-l", type=float)
    cmd.add_argument("--influent-flow-m3d", type=float)
    cmd.add_argument("--influent-ammonia-mg-l", type=float)
    cmd.add_argument("--balance-tank-level-pct", type=float)
    cmd = leaf(g, "readings", "return_liquors_readings", "list return liquor days")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "return_liquors_summary", "return load and share")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "trend", "return_liquors_trend", "monthly return load")
    plant_arg(cmd, required=True)
    cmd = leaf(g, "balancing-plan", "return_liquors_plan", "metering rate for returns")
    plant_arg(cmd, required=True)
    cmd.add_argument("--balance-tank-volume-m3", type=float, required=True)
    cmd.add_argument("--return-hours", type=float, default=24.0)
    cmd = leaf(g, "compare", "return_liquors_compare", "rank plants by return share")
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
