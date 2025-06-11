"""Argument definitions for sewer-network commands.

Covers catchments, manholes, pipe segments, condition inspections, and
overflow (CSO) events. Levels are metres above datum, diameters are
millimetres, and inspection grades run 1 (best) to 5 (worst).
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    PLANT_REQUIRED,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

_CATCHMENT = CommandGroup(
    "catchment",
    "sewer catchments",
    Command(
        "add",
        "catchment_add",
        "add a catchment",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--area-ha", float, True),
        Arg("--population-equivalent", 0),
    ),
    Command(
        "list",
        "catchment_list",
        "list catchments",
        PLANT,
        Arg("--status", specs.CATCHMENT_STATUSES),
    ),
    Command("show", "catchment_show", "show a catchment", CODE),
    Command(
        "status",
        "catchment_status",
        "change catchment status",
        CODE,
        Arg("status", specs.CATCHMENT_STATUSES),
    ),
    Command(
        "forecast",
        "catchment_forecast",
        "growth and load forecast",
        CODE,
        Arg("--growth-pct-per-year", 1.0),
        Arg("--development-pe-per-year", 0),
        Arg("--horizon-years", 20),
        AS_OF,
    ),
    Command(
        "scenarios",
        "catchment_scenarios",
        "low/central/high growth",
        CODE,
        Arg("--horizon-years", 20),
        AS_OF,
    ),
    Command(
        "plant-forecast",
        "plant_growth_forecast",
        "all catchments of a plant",
        PLANT_REQUIRED,
        Arg("--growth-pct-per-year", 1.0),
        Arg("--development-pe-per-year", 0),
        Arg("--horizon-years", 20),
        AS_OF,
    ),
)

_MANHOLE = CommandGroup(
    "manhole",
    "manholes",
    Command(
        "add",
        "manhole_add",
        "add a manhole",
        CODE,
        Arg("--catchment", True),
        Arg("--depth-m", float, True),
        Arg("--cover-level-m", float, True),
        Arg("--invert-level-m", float, True),
        Arg("--location", ""),
    ),
    Command(
        "list",
        "manhole_list",
        "list manholes",
        "--catchment",
        Arg("--status", specs.MANHOLE_STATUSES),
    ),
    Command("show", "manhole_show", "show a manhole", CODE),
    Command(
        "status",
        "manhole_status",
        "change manhole status",
        CODE,
        Arg("status", specs.MANHOLE_STATUSES),
    ),
)


def register_network(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _CATCHMENT)
    register_group(leaf, group, _MANHOLE)

    g = group("pipe", "pipe segments")
    cmd = code_leaf(leaf, g, "add", "pipe_add", "add a pipe segment")
    cmd.add_argument("--upstream", required=True)
    cmd.add_argument("--downstream", required=True)
    cmd.add_argument("--diameter-mm", type=int, required=True)
    cmd.add_argument("--length-m", type=float, required=True)
    cmd.add_argument("--material", required=True, choices=specs.PIPE_MATERIALS)
    cmd.add_argument("--installed-on")
    cmd = leaf(g, "list", "pipe_list", "list pipe segments")
    cmd.add_argument("--catchment")
    status_filter(cmd, specs.PIPE_STATUSES)
    cmd.add_argument("--material", choices=specs.PIPE_MATERIALS)
    code_leaf(leaf, g, "show", "pipe_show", "show a pipe segment")
    cmd = code_leaf(leaf, g, "status", "pipe_status", "change pipe status")
    status_arg(cmd, specs.PIPE_STATUSES)
    cmd = leaf(g, "rehab-ranking", "pipe_rehab_ranking", "rehabilitation priority ranking")
    cmd.add_argument("--catchment")
    cmd.add_argument("--as-of")
    cmd.add_argument("--min-score", type=float, default=0.0)
    cmd.add_argument("--limit", type=int, default=100)
    cmd = leaf(g, "rehab-programme", "pipe_rehab_programme", "budget-limited rehab programme")
    cmd.add_argument("--budget", required=True, help="USD budget")
    cmd.add_argument("--catchment")
    cmd.add_argument("--as-of")

    g = group("inspection", "pipe inspections")
    cmd = code_leaf(leaf, g, "add", "inspection_add", "record a pipe inspection")
    cmd.add_argument("--pipe", required=True)
    cmd.add_argument("--inspected-on", required=True)
    cmd.add_argument("--method", required=True, choices=specs.INSPECTION_METHODS)
    cmd.add_argument("--condition-grade", type=int, required=True)
    cmd.add_argument("--inspector", required=True)
    cmd.add_argument("--defects", default="")
    cmd.add_argument("--next-due-on")
    cmd = leaf(g, "list", "inspection_list", "list pipe inspections")
    cmd.add_argument("--pipe")
    cmd.add_argument("--min-grade", type=int)
    cmd = leaf(g, "due", "inspection_due", "pipes due for inspection")
    cmd.add_argument("--as-of")
    cmd = leaf(g, "condition", "inspection_condition", "condition summary by grade")
    cmd.add_argument("--catchment")

    g = group("overflow", "overflow (CSO) events")
    cmd = code_leaf(leaf, g, "add", "overflow_add", "record an overflow event")
    cmd.add_argument("--catchment", required=True)
    cmd.add_argument("--started-at", required=True)
    cmd.add_argument("--cause", required=True, choices=specs.OVERFLOW_CAUSES)
    cmd.add_argument("--estimated-volume-m3", type=float, default=0.0)
    cmd.add_argument("--manhole")
    cmd.add_argument("--receiving-water", default="")
    cmd.add_argument("--ended-at")
    cmd = leaf(g, "list", "overflow_list", "list overflow events")
    cmd.add_argument("--catchment")
    status_filter(cmd, specs.OVERFLOW_STATUSES)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = code_leaf(leaf, g, "transition", "overflow_transition", "move an overflow event")
    status_arg(cmd, specs.OVERFLOW_STATUSES)
    cmd.add_argument("--ended-at")
    cmd.add_argument("--estimated-volume-m3", type=float)
    cmd = leaf(g, "summary", "overflow_summary", "overflow volume and duration summary")
    cmd.add_argument("--catchment")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "compliance", "overflow_compliance", "spill frequency/duration assessment")
    cmd.add_argument("--catchment", required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd.add_argument("--max-spills", type=int, default=10)
    cmd.add_argument("--max-duration-hours", type=float, default=100.0)
    cmd = leaf(g, "network-compliance", "overflow_network_compliance", "all catchments")
    cmd.add_argument("--since")
    cmd.add_argument("--until")

    g = group("flood", "flood defences and freeboard")
    cmd = code_leaf(leaf, g, "add", "flood_add", "register a flood defence")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--kind", required=True, choices=specs.FLOOD_DEFENCE_KINDS)
    cmd.add_argument("--crest-level-m", type=float, required=True)
    cmd.add_argument("--design-flood-level-m", type=float, required=True)
    cmd.add_argument("--condition-grade", type=int, default=3)
    cmd.add_argument("--last-inspected-on")
    cmd = leaf(g, "list", "flood_list", "list flood defences")
    plant_arg(cmd)
    cmd.add_argument("--as-of")
    cmd = code_leaf(leaf, g, "inspect", "flood_inspect", "record a defence inspection")
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--condition-grade", type=int)
    cmd.add_argument("--crest-level-m", type=float)
    cmd = leaf(g, "summary", "flood_summary", "weakest defence and at-risk list")
    plant_arg(cmd)
    cmd.add_argument("--as-of")

    g = group("lining", "sewer lining and rehabilitation delivery")
    cmd = code_leaf(leaf, g, "project-add", "lining_project_add", "add a lining project")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--contractor", default="")
    cmd.add_argument("--budget", default="0")
    cmd.add_argument("--planned-start")
    cmd.add_argument("--planned-end")
    cmd = leaf(g, "projects", "lining_projects", "list lining projects")
    plant_arg(cmd)
    status_filter(cmd, specs.LINING_PROJECT_STATUSES)
    code_leaf(leaf, g, "project-show", "lining_project_show", "show a lining project")
    cmd = code_leaf(leaf, g, "project-status", "lining_project_status", "change project status")
    status_arg(cmd, specs.LINING_PROJECT_STATUSES)
    cmd = code_leaf(leaf, g, "run-add", "lining_run_add", "add a lining run")
    cmd.add_argument("project")
    cmd.add_argument("pipe")
    cmd.add_argument("method", choices=specs.LINING_METHODS)
    cmd.add_argument("--length-m", type=float, required=True)
    cmd.add_argument("--liner-diameter-mm", type=int, required=True)
    cmd.add_argument("--cost", default="0")
    cmd = leaf(g, "runs", "lining_runs", "list lining runs")
    cmd.add_argument("--project")
    status_filter(cmd, specs.LINING_RUN_STATUSES)
    code_leaf(leaf, g, "run-show", "lining_run_show", "show a lining run")
    cmd = code_leaf(leaf, g, "run-advance", "lining_run_advance", "advance a run stage")
    status_arg(cmd, specs.LINING_RUN_STATUSES)
    cmd.add_argument("--on-date")
    cmd = code_leaf(leaf, g, "qa", "lining_qa", "record a QA test")
    cmd.add_argument("run")
    cmd.add_argument("--tested-on", required=True)
    cmd.add_argument("test_kind")
    cmd.add_argument("result", choices=("pass", "fail"))
    cmd.add_argument("--measured-value", type=float)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "qa-tests", "lining_qa_tests", "list QA tests")
    cmd.add_argument("--run")
    code_leaf(leaf, g, "summary", "lining_summary", "metres by stage and budget")
    cmd = code_leaf(leaf, g, "forecast", "lining_forecast", "weeks to finish remaining metres")
    cmd.add_argument("--metres-per-week", type=float, required=True)
    cmd = leaf(g, "rehab-summary", "lining_rehab_summary", "plant lining delivery")
    plant_arg(cmd, required=True)
