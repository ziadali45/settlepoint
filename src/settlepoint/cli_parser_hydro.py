"""Argument definitions for hydraulic calibration and RDII commands.

Both areas interrogate the sewer network rather than the works:
calibration confronts the hydraulic model with field observations,
and RDII measures how much rainfall reaches the sewer per
catchment. They register together so the network parser stays
about the physical assets.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf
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


# Catchment plus optional date window: the RDII query shape.
_RDII_SCOPE = (Arg("--catchment", True), SINCE, UNTIL)

_RDII = CommandGroup(
    "rdii",
    "rainfall-derived inflow and infiltration",
    Command(
        "record",
        "rdii_record",
        "record a catchment flow and rainfall day",
        Arg("--catchment", True),
        Arg("--on-date", True),
        Arg("--flow-m3", float, True),
        Arg("--rainfall-mm", float, True),
        Arg("--peak-flow-m3d", float),
    ),
    Command("list", "rdii_list", "list catchment daily flows with excess", *_RDII_SCOPE),
    Command(
        "baseline", "rdii_baseline", "dry-weather baseline and base infiltration", *_RDII_SCOPE
    ),
    Command(
        "events",
        "rdii_events",
        "storm events with RDII volume and R-value",
        *_RDII_SCOPE,
        Arg("--min-rain-mm", 5.0),
    ),
    Command(
        "summary",
        "rdii_summary",
        "overall R-value and rehabilitation priority",
        *_RDII_SCOPE,
        Arg("--min-rain-mm", 5.0),
    ),
    Command("seasonal", "rdii_seasonal", "seasonal rainfall and excess summary", *_RDII_SCOPE),
    Command(
        "rank",
        "rdii_rank",
        "rank catchments by R-value",
        PLANT,
        SINCE,
        UNTIL,
        Arg("--min-rain-mm", 5.0),
    ),
    Command("response", "rdii_response", "R-value by storm size band", *_RDII_SCOPE),
)


def register_hydro(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _CALIBRATION)
    register_group(leaf, group, _RDII)
