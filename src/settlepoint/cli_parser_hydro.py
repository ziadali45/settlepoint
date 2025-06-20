"""Argument definitions for hydraulic calibration and RDII commands.

Both areas interrogate the sewer network rather than the works:
calibration confronts the hydraulic model with field observations,
and RDII measures how much rainfall reaches the sewer per
catchment. They register together so the network parser stays
about the physical assets.
"""

from __future__ import annotations

import argparse
from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, plant_arg
from settlepoint.cli_parser_spec import (
    AS_OF,
    CODE,
    PLANT,
    SINCE,
    UNTIL,
    Arg,
    Command,
    CommandGroup,
    register_group,
)

_CALIBRATION = CommandGroup(
    "calibration",
    "hydraulic model calibration",
    Command(
        "record",
        "calibration_record",
        "record a calibration observation",
        CODE,
        Arg("--pipe", True),
        Arg("--on-date", True),
        Arg("--method", specs.CALIBRATION_METHODS, True),
        Arg("--observed-flow-l-s", float, True),
        Arg("--modelled-flow-l-s", float, True),
        Arg("--observed-level-m", float),
        Arg("--modelled-level-m", float),
        Arg("--note", ""),
    ),
    Command(
        "list",
        "calibration_list",
        "list calibration observations",
        "--pipe",
        "--catchment",
        Arg("--method", specs.CALIBRATION_METHODS),
        SINCE,
        UNTIL,
    ),
    Command("pipe", "calibration_pipe", "calibration error and verdict for a pipe", CODE),
    Command("cohorts", "calibration_cohorts", "calibration error by pipe material", "--catchment"),
    Command("catchment", "calibration_catchment", "catchment calibration status", CODE, AS_OF),
    Command(
        "worst",
        "calibration_worst",
        "pipes ranked by calibration RMSE",
        "--catchment",
        Arg("--limit", 10),
    ),
    Command(
        "overview", "calibration_overview", "calibration status of every catchment", PLANT, AS_OF
    ),
    Command(
        "adjust",
        "calibration_adjust",
        "accept a roughness adjustment",
        CODE,
        Arg("--pipe", True),
        Arg("--effective-from", True),
        Arg("--factor", float),
        Arg("--note", ""),
    ),
    Command(
        "adjustments", "calibration_adjustments", "list accepted roughness adjustments", "--pipe"
    ),
    Command(
        "methods", "calibration_methods", "calibration error by observation method", "--catchment"
    ),
)


def _catchment_arg(cmd: argparse.ArgumentParser, *, required: bool = False) -> None:
    cmd.add_argument("--catchment", required=required)


def _window_args(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--since")
    cmd.add_argument("--until")


def _rdii_scope(cmd: argparse.ArgumentParser) -> None:
    """Catchment plus optional date window: the RDII query shape."""
    _catchment_arg(cmd, required=True)
    _window_args(cmd)


def register_hydro(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _CALIBRATION)

    g = group("rdii", "rainfall-derived inflow and infiltration")
    cmd = leaf(g, "record", "rdii_record", "record a catchment flow and rainfall day")
    _catchment_arg(cmd, required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--flow-m3", type=float, required=True)
    cmd.add_argument("--rainfall-mm", type=float, required=True)
    cmd.add_argument("--peak-flow-m3d", type=float)
    cmd = leaf(g, "list", "rdii_list", "list catchment daily flows with excess")
    _rdii_scope(cmd)
    cmd = leaf(g, "baseline", "rdii_baseline", "dry-weather baseline and base infiltration")
    _rdii_scope(cmd)
    cmd = leaf(g, "events", "rdii_events", "storm events with RDII volume and R-value")
    _rdii_scope(cmd)
    cmd.add_argument("--min-rain-mm", type=float, default=5.0)
    cmd = leaf(g, "summary", "rdii_summary", "overall R-value and rehabilitation priority")
    _rdii_scope(cmd)
    cmd.add_argument("--min-rain-mm", type=float, default=5.0)
    cmd = leaf(g, "seasonal", "rdii_seasonal", "seasonal rainfall and excess summary")
    _rdii_scope(cmd)
    cmd = leaf(g, "rank", "rdii_rank", "rank catchments by R-value")
    plant_arg(cmd)
    _window_args(cmd)
    cmd.add_argument("--min-rain-mm", type=float, default=5.0)
    cmd = leaf(g, "response", "rdii_response", "R-value by storm size band")
    _rdii_scope(cmd)
