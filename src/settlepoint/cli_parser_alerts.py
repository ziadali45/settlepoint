"""Argument definitions for alarm and odour commands.

Alarm management and odour-complaint commands register here;
``cli_parser`` calls each group at its place in the overall
operations command order.
"""

from __future__ import annotations

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter


def register_alarm(leaf: Leaf, group: Group) -> None:
    g = group("alarm", "alarm management")
    cmd = code_leaf(leaf, g, "raise", "alarm_raise", "raise an alarm")
    plant_arg(cmd, required=True)
    cmd.add_argument("--source", required=True)
    cmd.add_argument("--severity", default="medium", choices=specs.ALARM_SEVERITIES)
    cmd.add_argument("--message", default="")
    cmd.add_argument("--asset")
    cmd.add_argument("--raised-at")
    cmd = leaf(g, "list", "alarm_list", "list alarms")
    plant_arg(cmd)
    status_filter(cmd, specs.ALARM_STATUSES)
    cmd.add_argument("--severity", choices=specs.ALARM_SEVERITIES)
    cmd = code_leaf(leaf, g, "acknowledge", "alarm_acknowledge", "acknowledge an alarm")
    cmd.add_argument("--at")
    cmd = code_leaf(leaf, g, "shelve", "alarm_shelve", "shelve an alarm for a few hours")
    cmd.add_argument("--hours", type=float, required=True)
    cmd.add_argument("--at")
    cmd = code_leaf(leaf, g, "clear", "alarm_clear", "clear an alarm")
    cmd.add_argument("--at")
    cmd = leaf(g, "summary", "alarm_summary", "escalations and response times")
    plant_arg(cmd)
    cmd.add_argument("--as-of")


def register_odour(leaf: Leaf, group: Group) -> None:
    g = group("odour", "odour complaints")
    cmd = code_leaf(leaf, g, "add", "odour_add", "record an odour complaint")
    plant_arg(cmd, required=True)
    cmd.add_argument("--received-at", required=True)
    cmd.add_argument("--complainant", default="")
    cmd.add_argument("--location", default="")
    cmd.add_argument("--source", default="unknown", choices=specs.ODOUR_SOURCES)
    cmd.add_argument("--intensity", type=int, default=3)
    cmd.add_argument("--wind-direction", default="")
    cmd.add_argument("--description", default="")
    cmd = leaf(g, "list", "odour_list", "list odour complaints")
    plant_arg(cmd)
    status_filter(cmd, specs.ODOUR_STATUSES)
    cmd.add_argument("--source", choices=specs.ODOUR_SOURCES)
    cmd = code_leaf(leaf, g, "transition", "odour_transition", "move an odour complaint")
    status_arg(cmd, specs.ODOUR_STATUSES)
    cmd.add_argument("--at")
    cmd.add_argument("--resolution", default="")
    cmd = leaf(g, "summary", "odour_summary", "hotspots and response times")
    plant_arg(cmd)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
