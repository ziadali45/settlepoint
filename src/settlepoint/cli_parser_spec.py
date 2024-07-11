"""Declarative command-group registration for the argument parser.

Most command groups share one shape: a named group of leaf commands,
each leaf taking a short list of arguments (an entity code, a plant
filter, typed measurements, a status choice). Writing that shape out
as imperative ``add_argument`` calls per group repeats the same
registration logic dozens of times, so groups are declared as data
tables instead and registered through :func:`register_group`.

A group table is ``(group_name, group_help, leaves)`` and a leaf is
``(name, handler, help, arguments)`` (arguments may be omitted).
Each argument is either a plain name (``"code"``, ``"--plant"``) or a
tuple whose second element says what kind of argument it is:

- ``("--flow-m3d", float, True)``: required, converted with ``float``
  (``int`` and ``str`` work the same way);
- ``("--flow-m3d", float)``: optional typed argument, default ``None``;
- ``("--plant", True)``: required string argument;
- ``("--kind", "sand")``, ``("--max-sor-m-h", 1.5)``,
  ``("--limit", 100)``: a default value; numeric defaults also set
  the conversion type, exactly as ``type=`` plus ``default=`` would;
- ``("--status", specs.PLANT_STATUSES)``: restricted to those choices,
  with a third element of ``True`` for required or a value for the
  default (``("--severity", specs.ALARM_SEVERITIES, "medium")``);
- ``("--failed", bool)``: a ``store_true`` flag;
- ``("--batch", list)``: a repeatable ``append`` argument, required
  when a third element of ``True`` follows.

A fourth element is the argument's help text and a fifth its ``dest``
override, for the rare arguments that need them:
``("--from", str, True, None, "handed_from")``.

Argument order in a table is the order arguments are added, so help
output and parsing behaviour match the imperative form exactly.
"""

from __future__ import annotations

import argparse
from typing import Any

from settlepoint.cli_parser_ops import Group, Leaf

# What may appear after an argument name in a table: a conversion type
# (float/int/str), bool for a flag, list for a repeatable argument,
# True for a required string, a default value, or a choices tuple.
ArgKind = (
    type[float]
    | type[int]
    | type[str]
    | type[bool]
    | type[list[str]]
    | bool
    | str
    | float
    | int
    | tuple[str, ...]
    | tuple[int, ...]
)
ArgSpec = (
    str
    | tuple[str, ArgKind]
    | tuple[str, ArgKind, ArgKind]
    | tuple[str, ArgKind, ArgKind, str | None]
    | tuple[str, ArgKind, ArgKind, str | None, str]
)
LeafSpec = tuple[str, str, str] | tuple[str, str, str, tuple[ArgSpec, ...]]
GroupSpec = tuple[str, str, tuple[LeafSpec, ...]]

# The argument shapes nearly every group repeats.
CODE: ArgSpec = "code"
PLANT: ArgSpec = "--plant"
PLANT_REQUIRED: ArgSpec = ("--plant", True)
SINCE: ArgSpec = "--since"
UNTIL: ArgSpec = "--until"
SINCE_REQUIRED: ArgSpec = ("--since", True)
UNTIL_REQUIRED: ArgSpec = ("--until", True)
AS_OF: ArgSpec = "--as-of"


def _add_argument(cmd: argparse.ArgumentParser, spec: ArgSpec) -> None:
    if isinstance(spec, str):
        cmd.add_argument(spec)
        return
    name, kind = spec[0], spec[1]
    third = spec[2] if len(spec) > 2 else None
    kwargs: dict[str, Any] = {}
    if len(spec) > 3 and spec[3] is not None:
        kwargs["help"] = spec[3]
    if len(spec) > 4:
        kwargs["dest"] = spec[4]
    if kind is bool:
        kwargs["action"] = "store_true"
    elif kind is list:
        kwargs["action"] = "append"
        if third is True:
            kwargs["required"] = True
    elif isinstance(kind, tuple):
        kwargs["choices"] = kind
        if third is True:
            kwargs["required"] = True
        elif third is not None:
            kwargs["default"] = third
    elif kind is float or kind is int:
        kwargs["type"] = kind
        if third is True:
            kwargs["required"] = True
        elif third is not None:
            kwargs["default"] = third
    elif kind is str:
        if third is True:
            kwargs["required"] = True
        elif third is not None:
            kwargs["default"] = third
    elif kind is True:
        kwargs["required"] = True
    else:
        # A bare default value; numeric defaults imply their type so
        # values from the command line are converted, not left as text.
        kwargs["default"] = kind
        if isinstance(kind, float):
            kwargs["type"] = float
        elif isinstance(kind, int):
            kwargs["type"] = int
    cmd.add_argument(name, **kwargs)


def register_leaf(leaf: Leaf, parent: Any, spec: LeafSpec) -> None:
    """Register one leaf command described by a table row."""
    name, handler, help_text = spec[0], spec[1], spec[2]
    cmd = leaf(parent, name, handler, help_text)
    if len(spec) > 3:
        for argument in spec[3]:
            _add_argument(cmd, argument)


def register_group(leaf: Leaf, group: Group, spec: GroupSpec) -> None:
    """Register a whole command group described by a table."""
    name, help_text, leaves = spec
    parent = group(name, help_text)
    for leaf_spec in leaves:
        register_leaf(leaf, parent, leaf_spec)
