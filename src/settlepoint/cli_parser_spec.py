"""Declarative command-group registration for the argument parser.

Most command groups share one shape: a named group of leaf commands,
each leaf taking a short list of arguments (an entity code, a plant
filter, typed measurements, a status choice). Writing that shape out
as imperative ``add_argument`` calls per group repeats the same
registration logic dozens of times, so groups are declared as data
tables instead and registered through :func:`register_group`.

A table is a :class:`CommandGroup` of :class:`Command` rows. Each
argument in a row is either a plain name (``"code"``, ``"--plant"``)
or an :class:`Arg` whose second element says what kind it is:

- ``Arg("--flow-m3d", float, True)``: required, converted with
  ``float`` (``int`` and ``str`` work the same way);
- ``Arg("--flow-m3d", float)``: optional typed argument, default
  ``None``;
- ``Arg("--plant", True)``: required string argument;
- ``Arg("--kind", "sand")``, ``Arg("--max-sor-m-h", 1.5)``,
  ``Arg("--limit", 100)``: a default value; numeric defaults also
  set the conversion type, as ``type=`` plus ``default=`` would;
- ``Arg("--status", specs.PLANT_STATUSES)``: restricted to those
  choices, with a third element of ``True`` for required or a value
  for the default (``Arg("--severity", specs.ALARM_SEVERITIES,
  "medium")``);
- ``Arg("--failed", bool)``: a ``store_true`` flag;
- ``Arg("--batch", list)``: a repeatable ``append`` argument,
  required when a third element of ``True`` follows.

Rare arguments take ``help_text=`` or ``dest=`` keywords:
``Arg("--from", str, True, dest="handed_from")``. Argument order in
a table is the order arguments are added, so help output and parsing
behaviour match the imperative form exactly.

Most handler names are mechanical: the group prefix plus the
command name with dashes as underscores (``toxicity`` +
``programme-add`` -> ``toxicity_programme_add``). Rows written
with :func:`command` omit the handler and derive it that way;
the prefix defaults to the group name and can be stated with
``handler_prefix=`` when it differs (``storm-compliance`` rows
dispatch to ``storm_*`` handlers). Rows whose handler does not
follow the pattern keep the explicit :class:`Command` form.
"""

from __future__ import annotations

import argparse
from typing import Any

from settlepoint.cli_parser_ops import Group, Leaf

# What may follow an argument name: a conversion type (float/int/str),
# bool for a flag, list for a repeatable argument, True for a required
# string, a default value, or a choices tuple.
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


class Arg:
    """One argument in a command table; see the module docstring."""

    __slots__ = ("dest", "help_text", "kind", "name", "third")

    def __init__(
        self,
        name: str,
        kind: ArgKind | None = None,
        third: ArgKind | None = None,
        *,
        help_text: str | None = None,
        dest: str | None = None,
    ) -> None:
        self.name = name
        self.kind = kind
        self.third = third
        self.help_text = help_text
        self.dest = dest


ArgSpec = str | Arg


class Command:
    """One leaf command: name, handler, help and its arguments.

    A ``None`` handler derives from the group prefix at
    registration; see :func:`command`.
    """

    __slots__ = ("arguments", "handler", "help_text", "name")

    def __init__(self, name: str, handler: str | None, help_text: str, *arguments: ArgSpec) -> None:
        self.name = name
        self.handler = handler
        self.help_text = help_text
        self.arguments = arguments


def command(name: str, help_text: str, *arguments: ArgSpec) -> Command:
    """A leaf row whose handler derives from the group prefix."""
    return Command(name, None, help_text, *arguments)


class CommandGroup:
    """A named group of leaf commands sharing a command prefix."""

    __slots__ = ("commands", "handler_prefix", "help_text", "name")

    def __init__(
        self, name: str, help_text: str, *commands: Command, handler_prefix: str | None = None
    ) -> None:
        self.name = name
        self.help_text = help_text
        self.commands = commands
        self.handler_prefix = handler_prefix or name.replace("-", "_")


# The argument shapes nearly every group repeats.
CODE: ArgSpec = "code"
PLANT: ArgSpec = "--plant"
PLANT_REQUIRED: ArgSpec = Arg("--plant", True)
SINCE: ArgSpec = "--since"
UNTIL: ArgSpec = "--until"
SINCE_REQUIRED: ArgSpec = Arg("--since", True)
UNTIL_REQUIRED: ArgSpec = Arg("--until", True)
AS_OF: ArgSpec = "--as-of"


def _add_argument(cmd: argparse.ArgumentParser, spec: ArgSpec) -> None:
    if isinstance(spec, str):
        cmd.add_argument(spec)
        return
    kind, third = spec.kind, spec.third
    kwargs: dict[str, Any] = {}
    if spec.help_text is not None:
        kwargs["help"] = spec.help_text
    if spec.dest is not None:
        kwargs["dest"] = spec.dest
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
    elif kind is str or kind is True:
        if third is True or kind is True:
            kwargs["required"] = True
        elif third is not None:
            kwargs["default"] = third
    else:
        # A bare default value; numeric defaults imply their type so
        # values from the command line are converted, not left as text.
        kwargs["default"] = kind
        if isinstance(kind, float):
            kwargs["type"] = float
        elif isinstance(kind, int):
            kwargs["type"] = int
    cmd.add_argument(spec.name, **kwargs)


def register_leaf(
    leaf: Leaf, parent: Any, command: Command, handler_prefix: str | None = None
) -> None:
    """Register one leaf command described by a table row."""
    handler = command.handler
    if handler is None:
        if handler_prefix is None:
            raise ValueError(f"command {command.name!r} needs a handler or a group prefix")
        handler = f"{handler_prefix}_{command.name.replace('-', '_')}"
    cmd = leaf(parent, command.name, handler, command.help_text)
    for argument in command.arguments:
        _add_argument(cmd, argument)


def register_group(leaf: Leaf, group: Group, spec: CommandGroup) -> None:
    """Register a whole command group described by a table."""
    parent = group(spec.name, spec.help_text)
    for row in spec.commands:
        register_leaf(leaf, parent, row, spec.handler_prefix)
