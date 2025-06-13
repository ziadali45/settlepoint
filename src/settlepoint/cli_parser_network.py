"""Argument definitions for sewer-network commands.

Covers catchments, manholes, pipe segments, condition inspections, and
overflow (CSO) events. Levels are metres above datum, diameters are
millimetres, and inspection grades run 1 (best) to 5 (worst).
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
    UNTIL,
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


_PIPE = CommandGroup(
    "pipe",
    "pipe segments",
    Command(
        "add",
        "pipe_add",
        "add a pipe segment",
        CODE,
        Arg("--upstream", True),
        Arg("--downstream", True),
        Arg("--diameter-mm", int, True),
        Arg("--length-m", float, True),
        Arg("--material", specs.PIPE_MATERIALS, True),
        "--installed-on",
    ),
    Command(
        "list",
        "pipe_list",
        "list pipe segments",
        "--catchment",
        Arg("--status", specs.PIPE_STATUSES),
        Arg("--material", specs.PIPE_MATERIALS),
    ),
    Command("show", "pipe_show", "show a pipe segment", CODE),
    Command(
        "status", "pipe_status", "change pipe status", CODE, Arg("status", specs.PIPE_STATUSES)
    ),
    Command(
        "rehab-ranking",
        "pipe_rehab_ranking",
        "rehabilitation priority ranking",
        "--catchment",
        AS_OF,
        Arg("--min-score", 0.0),
        Arg("--limit", 100),
    ),
    Command(
        "rehab-programme",
        "pipe_rehab_programme",
        "budget-limited rehab programme",
        Arg("--budget", True, help_text="USD budget"),
        "--catchment",
        AS_OF,
    ),
)

_INSPECTION = CommandGroup(
    "inspection",
    "pipe inspections",
    Command(
        "add",
        "inspection_add",
        "record a pipe inspection",
        CODE,
        Arg("--pipe", True),
        Arg("--inspected-on", True),
        Arg("--method", specs.INSPECTION_METHODS, True),
        Arg("--condition-grade", int, True),
        Arg("--inspector", True),
        Arg("--defects", ""),
        "--next-due-on",
    ),
    Command("list", "inspection_list", "list pipe inspections", "--pipe", Arg("--min-grade", int)),
    Command("due", "inspection_due", "pipes due for inspection", AS_OF),
    Command("condition", "inspection_condition", "condition summary by grade", "--catchment"),
)


_OVERFLOW = CommandGroup(
    "overflow",
    "overflow (CSO) events",
    Command(
        "add",
        "overflow_add",
        "record an overflow event",
        CODE,
        Arg("--catchment", True),
        Arg("--started-at", True),
        Arg("--cause", specs.OVERFLOW_CAUSES, True),
        Arg("--estimated-volume-m3", 0.0),
        "--manhole",
        Arg("--receiving-water", ""),
        "--ended-at",
    ),
    Command(
        "list",
        "overflow_list",
        "list overflow events",
        "--catchment",
        Arg("--status", specs.OVERFLOW_STATUSES),
        SINCE,
        UNTIL,
    ),
    Command(
        "transition",
        "overflow_transition",
        "move an overflow event",
        CODE,
        Arg("status", specs.OVERFLOW_STATUSES),
        "--ended-at",
        Arg("--estimated-volume-m3", float),
    ),
    Command(
        "summary",
        "overflow_summary",
        "overflow volume and duration summary",
        "--catchment",
        SINCE,
        UNTIL,
    ),
    Command(
        "compliance",
        "overflow_compliance",
        "spill frequency/duration assessment",
        Arg("--catchment", True),
        SINCE,
        UNTIL,
        Arg("--max-spills", 10),
        Arg("--max-duration-hours", 100.0),
    ),
    Command("network-compliance", "overflow_network_compliance", "all catchments", SINCE, UNTIL),
)

_FLOOD = CommandGroup(
    "flood",
    "flood defences and freeboard",
    Command(
        "add",
        "flood_add",
        "register a flood defence",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--kind", specs.FLOOD_DEFENCE_KINDS, True),
        Arg("--crest-level-m", float, True),
        Arg("--design-flood-level-m", float, True),
        Arg("--condition-grade", 3),
        "--last-inspected-on",
    ),
    Command("list", "flood_list", "list flood defences", PLANT, AS_OF),
    Command(
        "inspect",
        "flood_inspect",
        "record a defence inspection",
        CODE,
        Arg("--on-date", True),
        Arg("--condition-grade", int),
        Arg("--crest-level-m", float),
    ),
    Command("summary", "flood_summary", "weakest defence and at-risk list", PLANT, AS_OF),
)


_LINING = CommandGroup(
    "lining",
    "sewer lining and rehabilitation delivery",
    Command(
        "project-add",
        "lining_project_add",
        "add a lining project",
        CODE,
        PLANT_REQUIRED,
        "name",
        Arg("--contractor", ""),
        Arg("--budget", "0"),
        "--planned-start",
        "--planned-end",
    ),
    Command(
        "projects",
        "lining_projects",
        "list lining projects",
        PLANT,
        Arg("--status", specs.LINING_PROJECT_STATUSES),
    ),
    Command("project-show", "lining_project_show", "show a lining project", CODE),
    Command(
        "project-status",
        "lining_project_status",
        "change project status",
        CODE,
        Arg("status", specs.LINING_PROJECT_STATUSES),
    ),
    Command(
        "run-add",
        "lining_run_add",
        "add a lining run",
        CODE,
        "project",
        "pipe",
        Arg("method", specs.LINING_METHODS),
        Arg("--length-m", float, True),
        Arg("--liner-diameter-mm", int, True),
        Arg("--cost", "0"),
    ),
    Command(
        "runs",
        "lining_runs",
        "list lining runs",
        "--project",
        Arg("--status", specs.LINING_RUN_STATUSES),
    ),
    Command("run-show", "lining_run_show", "show a lining run", CODE),
    Command(
        "run-advance",
        "lining_run_advance",
        "advance a run stage",
        CODE,
        Arg("status", specs.LINING_RUN_STATUSES),
        "--on-date",
    ),
    Command(
        "qa",
        "lining_qa",
        "record a QA test",
        CODE,
        "run",
        Arg("--tested-on", True),
        "test_kind",
        Arg("result", ("pass", "fail")),
        Arg("--measured-value", float),
        Arg("--note", ""),
    ),
    Command("qa-tests", "lining_qa_tests", "list QA tests", "--run"),
    Command("summary", "lining_summary", "metres by stage and budget", CODE),
    Command(
        "forecast",
        "lining_forecast",
        "weeks to finish remaining metres",
        CODE,
        Arg("--metres-per-week", float, True),
    ),
    Command("rehab-summary", "lining_rehab_summary", "plant lining delivery", PLANT_REQUIRED),
)


def register_network(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _CATCHMENT)
    register_group(leaf, group, _MANHOLE)
    register_group(leaf, group, _PIPE)
    register_group(leaf, group, _INSPECTION)
    register_group(leaf, group, _OVERFLOW)
    register_group(leaf, group, _FLOOD)
    register_group(leaf, group, _LINING)
