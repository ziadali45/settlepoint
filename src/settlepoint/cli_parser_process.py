"""Argument definitions for process-control commands.

Nutrient, membrane, sludge-age and clarifier control, storm-tank
storage, and the other treatment-process areas register here so
the analytics parser stays about reporting over recorded data.
"""

from __future__ import annotations

from typing import Any

from settlepoint.cli_parser_ops import Group, Leaf


def register_process(sub: Any, leaf: Leaf, group: Group) -> None:
    """Register process-control command groups (added per area)."""
