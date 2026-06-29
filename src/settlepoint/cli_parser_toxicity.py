"""Argument definitions for whole-effluent toxicity testing."""

from __future__ import annotations

from typing import Any

from settlepoint import toxicity, toxicity_retests, toxicity_tests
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

_TOXICITY = CommandGroup(
    "toxicity",
    "whole-effluent toxicity testing",
    command(
        "programme-add",
        "register a WET programme",
        CODE,
        PLANT_REQUIRED,
        Arg("--name", True),
        Arg("--species", tuple(toxicity.SPECIES), True),
        Arg("--test-kind", toxicity.TEST_KINDS, True),
        Arg("--endpoint", toxicity.ENDPOINTS, True),
        Arg("--interval-days", int, True),
        Arg("--tu-limit", float, True),
        Arg("--control-min-survival-pct", 90.0),
    ),
    command(
        "programme-list", "list WET programmes", PLANT, Arg("--status", toxicity.PROGRAMME_STATUSES)
    ),
    command("programme-show", "show a WET programme", CODE),
    command(
        "programme-status",
        "change programme status",
        CODE,
        Arg("status", toxicity.PROGRAMME_STATUSES),
    ),
    command(
        "programme-limit",
        "restate TU and control limits",
        CODE,
        Arg("--tu-limit", float, True),
        Arg("--control-min-survival-pct", float, True),
    ),
    command("species", "species, kinds and endpoints register"),
    command(
        "test-add",
        "record a WET test",
        CODE,
        Arg("--programme", True),
        Arg("--sampled-on", True),
        Arg("--started-on", True),
        Arg("--laboratory", True),
        Arg("--control-survival-pct", float, True),
        Arg("--temperature-c", 23.0),
        Arg("--dissolved-oxygen-mg-l", 7.0),
        Arg("--ph", 7.5),
    ),
    command(
        "test-list",
        "list WET tests",
        "--programme",
        PLANT,
        Arg("--status", toxicity_tests.TEST_STATUSES),
        SINCE,
        UNTIL,
    ),
    command("test-show", "show a WET test", CODE),
    command("test-void", "void a WET test with a reason", CODE, Arg("--reason", True)),
    command(
        "dilution-add",
        "add a dilution-series row",
        Arg("--test", True),
        Arg("--effluent-pct", float, True),
        Arg("--replicates", int, True),
        Arg("--mean-response", float, True),
        Arg("--sd-response", float, True),
    ),
    command("dilution-list", "list dilution-series rows", Arg("--test", True)),
    command("evaluate", "evaluate LC50/EC50, NOEC and TU", CODE),
    command(
        "retest-add",
        "open a repeat/retest",
        CODE,
        Arg("--test", True),
        Arg("--requested-on", True),
        Arg("--reason", toxicity_retests.RETEST_REASONS, True),
        Arg("--owner", True),
        "--due-on",
    ),
    command(
        "retest-list", "list retests", PLANT, Arg("--status", toxicity_retests.RETEST_STATUSES)
    ),
    command("retest-show", "show a retest", CODE),
    command(
        "retest-status",
        "move a retest",
        CODE,
        Arg("status", toxicity_retests.RETEST_STATUSES),
        "--due-on",
        "--replacement-test",
        "--completed-on",
    ),
    command("compliance", "programme TU compliance verdict", Arg("--programme", True), AS_OF),
    command("history", "evaluated test history for a programme", Arg("--programme", True)),
    command("exceedances", "tests above their TU limit", PLANT, SINCE, UNTIL),
    command("invalid", "tests invalidated by quality criteria", PLANT, SINCE, UNTIL),
    command("due", "programmes due a valid test", PLANT, AS_OF, Arg("--within-days", 30)),
    command(
        "summary", "toxicity levels and exceedances", PLANT_REQUIRED, SINCE_REQUIRED, UNTIL_REQUIRED
    ),
    command("trend", "monthly toxicity trend", PLANT_REQUIRED),
    command("compare", "rank plants by maximum toxic units", SINCE_REQUIRED, UNTIL_REQUIRED),
    command("watchlist", "programmes needing toxicity attention", AS_OF),
)


def register_toxicity(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _TOXICITY)
