"""Parser structure pins: leaf commands, handlers and argument shapes.

Registering a group from a declarative table must not silently change
the command surface users see (names, flags, defaults, choices, help).
"""

from __future__ import annotations

import argparse
from typing import Any

from settlepoint import specs
from settlepoint.cli import HANDLERS
from settlepoint.cli_parser import build_parser, leaf_commands
from settlepoint.cli_parser_spec import Arg, Command, CommandGroup, register_group

# dest, option strings, required, default, type name, choices, action, help
ArgShape = tuple[str, tuple[str, ...], bool, object, str | None, object, str, str | None]


def _shapes() -> dict[str, tuple[str, tuple[ArgShape, ...]]]:
    found: dict[str, tuple[str, tuple[ArgShape, ...]]] = {}

    def walk(parser: argparse.ArgumentParser, prefix: str) -> None:
        handler = parser.get_default("handler")
        if handler:
            found[prefix] = (
                handler,
                tuple(
                    (
                        action.dest,
                        tuple(action.option_strings),
                        action.required,
                        action.default,
                        getattr(action.type, "__name__", None),
                        tuple(action.choices) if action.choices else None,
                        type(action).__name__,
                        action.help,
                    )
                    for action in parser._actions
                    if not isinstance(action, argparse._SubParsersAction | argparse._HelpAction)
                ),
            )
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub_parser in action.choices.items():
                    walk(sub_parser, f"{prefix} {name}".strip())

    walk(build_parser(), "")
    return found


def _by_dest(shapes: dict[str, tuple[str, tuple[ArgShape, ...]]], path: str) -> dict[str, ArgShape]:
    return {arg[0]: arg for arg in shapes[path][1]}


def test_leaf_command_surface_is_stable() -> None:
    commands = leaf_commands(build_parser())
    assert len(commands) == 864
    assert len(set(commands)) == 864
    shapes = _shapes()
    assert sorted(shapes) == commands
    assert {handler for handler, _ in shapes.values()} <= set(HANDLERS)


def test_asset_group_argument_shapes() -> None:
    shapes = _shapes()
    handler, args = shapes["membrane add"]
    assert handler == "membrane_add"
    assert [(arg[0], arg[1], arg[2], arg[4]) for arg in args] == [
        ("code", (), True, None),
        ("plant", ("--plant",), True, None),
        ("name", (), True, None),
        ("membrane_area_m2", ("--membrane-area-m2",), True, "float"),
        ("design_flux_lmh", ("--design-flux-lmh",), True, "float"),
        ("max_tmp_kpa", ("--max-tmp-kpa",), True, "float"),
    ]
    handler, args = shapes["clarifier list"]
    assert handler == "clarifier_list"
    expected = [("plant", False, None, None), ("status", False, None, None)]
    assert [(arg[0], arg[2], arg[3], arg[5]) for arg in args] == expected
    assert _by_dest(shapes, "membrane list")["status"][5] == specs.MEMBRANE_TRAIN_STATUSES
    record = _by_dest(shapes, "membrane record")
    assert shapes["membrane record"][0] == "membrane_record"
    assert (record["temperature_c"][3], record["run_hours"][3]) == (20.0, 24.0)
    assert record["turbidity_ntu"][3] is None and record["on_date"][2] is True


def test_special_argument_shapes() -> None:
    shapes = _shapes()
    line = _by_dest(shapes, "invoice create")["line"]
    assert shapes["invoice create"][0] == "invoice_create"
    assert line[2] is True and line[6] == "_AppendAction"
    assert line[7] == "'description|quantity|unit-price', repeatable"
    batch = _by_dest(shapes, "sludge-route plan-build")["batch"]
    assert batch[3] is None and batch[6] == "_AppendAction"
    custody = shapes["sample custody"][1]
    dests = ["sample", "handed_from", "handed_to", "at", "condition", "seal_code", "note"]
    assert [arg[0] for arg in custody] == dests
    assert custody[4][3] == "sealed" and custody[4][5] == specs.CUSTODY_CONDITIONS
    cancelled = _by_dest(shapes, "entry close")["cancelled"]
    assert cancelled[3] is False and cancelled[6] == "_StoreTrueAction"
    limit = shapes["permit limit-add"][1]
    assert limit[1][5] == specs.PARAMETERS and limit[2][4] == "float"
    assert limit[4][3] == "daily"
    assert _by_dest(shapes, "budget set")["period"][7] == "YYYY-MM"
    assert _by_dest(shapes, "alarm raise")["severity"][3] == "medium"
    assert _by_dest(shapes, "alarm raise")["severity"][5] == specs.ALARM_SEVERITIES


def test_register_group_from_table() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)

    def leaf(parent: Any, name: str, handler: str, help_text: str) -> argparse.ArgumentParser:
        cmd: argparse.ArgumentParser = parent.add_parser(name, help=help_text)
        cmd.set_defaults(handler=handler)
        return cmd

    def group(name: str, help_text: str) -> argparse._SubParsersAction[Any]:
        cmd = sub.add_parser(name, help=help_text)
        return cmd.add_subparsers(dest=f"{name}_command", required=True)

    table = CommandGroup(
        "widget",
        "widgets",
        Command(
            "add",
            "widget_add",
            "add a widget",
            "code",
            Arg("--plant", True),
            Arg("--size", float, True),
            Arg("--count", 3),
            Arg("--kind", ("small", "large"), "small"),
            Arg("--shiny", bool),
            Arg("--tag", list),
            Arg("--note", ""),
            Arg("--ratio", float, 0.5),
            Arg("--label", str, "standard"),
        ),
        Command("list", "widget_list", "list widgets"),
    )
    register_group(leaf, group, table)
    args = parser.parse_args(
        ["widget", "add", "W1", "--plant", "NORTH", "--size", "2.5", "--shiny", "--tag", "a"]
    )
    assert args.handler == "widget_add"
    assert (args.code, args.plant, args.size, args.count) == ("W1", "NORTH", 2.5, 3)
    assert (args.kind, args.shiny, args.tag, args.note) == ("small", True, ["a"], "")
    assert (args.ratio, args.label) == (0.5, "standard")
    assert parser.parse_args(["widget", "list"]).handler == "widget_list"
