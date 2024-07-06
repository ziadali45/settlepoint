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
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg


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
    g = group("calibration", "hydraulic model calibration")
    cmd = code_leaf(leaf, g, "record", "calibration_record", "record a calibration observation")
    cmd.add_argument("--pipe", required=True)
    cmd.add_argument("--on-date", required=True)
    cmd.add_argument("--method", required=True, choices=specs.CALIBRATION_METHODS)
    cmd.add_argument("--observed-flow-l-s", type=float, required=True)
    cmd.add_argument("--modelled-flow-l-s", type=float, required=True)
    cmd.add_argument("--observed-level-m", type=float)
    cmd.add_argument("--modelled-level-m", type=float)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "list", "calibration_list", "list calibration observations")
    cmd.add_argument("--pipe")
    _catchment_arg(cmd)
    cmd.add_argument("--method", choices=specs.CALIBRATION_METHODS)
    _window_args(cmd)
    code_leaf(leaf, g, "pipe", "calibration_pipe", "calibration error and verdict for a pipe")
    cmd = leaf(g, "cohorts", "calibration_cohorts", "calibration error by pipe material")
    _catchment_arg(cmd)
    cmd = code_leaf(leaf, g, "catchment", "calibration_catchment", "catchment calibration status")
    cmd.add_argument("--as-of")
    cmd = leaf(g, "worst", "calibration_worst", "pipes ranked by calibration RMSE")
    _catchment_arg(cmd)
    cmd.add_argument("--limit", type=int, default=10)
    cmd = leaf(g, "overview", "calibration_overview", "calibration status of every catchment")
    plant_arg(cmd)
    cmd.add_argument("--as-of")
    cmd = code_leaf(leaf, g, "adjust", "calibration_adjust", "accept a roughness adjustment")
    cmd.add_argument("--pipe", required=True)
    cmd.add_argument("--effective-from", required=True)
    cmd.add_argument("--factor", type=float)
    cmd.add_argument("--note", default="")
    cmd = leaf(g, "adjustments", "calibration_adjustments", "list accepted roughness adjustments")
    cmd.add_argument("--pipe")
    cmd = leaf(g, "methods", "calibration_methods", "calibration error by observation method")
    _catchment_arg(cmd)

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
