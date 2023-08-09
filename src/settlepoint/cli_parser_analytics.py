"""Argument definitions for analytical commands.

Storm reporting, process control, hydraulics, forecasting and metrics
read across the operational tables; they register here so the
operations parser stays about recording things.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.cli_parser_ops import Group, Leaf, code_leaf, plant_arg, status_arg, status_filter


def register_analytics(sub: Any, leaf: Leaf, group: Group) -> None:
    g = group("storm", "storm events and wet-weather reporting")
    cmd = code_leaf(leaf, g, "add", "storm_add", "record a storm event")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--started-at", required=True)
    cmd.add_argument("--ended-at")
    cmd.add_argument("--rainfall-mm", type=float, default=0.0)
    cmd.add_argument("--peak-flow-m3d", type=float)
    cmd = leaf(g, "list", "storm_list", "list storm events")
    plant_arg(cmd)
    status_filter(cmd, specs.STORM_STATUSES)
    code_leaf(leaf, g, "show", "storm_show", "show a storm event")
    cmd = code_leaf(leaf, g, "transition", "storm_transition", "move a storm event")
    status_arg(cmd, specs.STORM_STATUSES)
    cmd.add_argument("--ended-at")
    cmd.add_argument("--rainfall-mm", type=float)
    cmd.add_argument("--peak-flow-m3d", type=float)
    code_leaf(leaf, g, "report", "storm_report", "spills and flow during a storm")
    cmd = leaf(g, "season", "storm_season", "season storm and spill totals")
    plant_arg(cmd, required=True)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)

    g = group("spc", "statistical process control")
    cmd = leaf(g, "chart", "spc_chart", "control chart for a result series")
    plant_arg(cmd, required=True)
    cmd.add_argument("--point", required=True, choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd.add_argument("--against-baseline", action="store_true")
    cmd = leaf(g, "baseline-set", "spc_baseline_set", "freeze a control baseline")
    plant_arg(cmd, required=True)
    cmd.add_argument("--point", required=True, choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--since", required=True)
    cmd.add_argument("--until", required=True)
    cmd = leaf(g, "baselines", "spc_baselines", "list control baselines")
    plant_arg(cmd)
    cmd = leaf(g, "capability", "spc_capability", "capability against an upper limit")
    plant_arg(cmd, required=True)
    cmd.add_argument("--point", required=True, choices=specs.SAMPLE_POINTS)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--upper-limit", type=float, required=True)
    cmd.add_argument("--since")
    cmd.add_argument("--until")

    g = group("hydraulics", "hydraulic capacity modelling")
    code_leaf(leaf, g, "pipe", "hydraulics_pipe", "full-bore capacity of one pipe")
    code_leaf(leaf, g, "catchment", "hydraulics_catchment", "catchment bottleneck capacity")
    cmd = leaf(g, "headroom", "hydraulics_headroom", "plant capacity headroom scenarios")
    plant_arg(cmd, required=True)
    cmd.add_argument("--growth-pct-per-year", type=float, default=0.0)
    cmd.add_argument("--horizon-years", type=int, default=10)
    cmd.add_argument("--peak-factor", type=float, default=1.0)

    g = group("sensor", "sensor telemetry")
    cmd = code_leaf(leaf, g, "add", "sensor_add", "add a sensor")
    plant_arg(cmd, required=True)
    cmd.add_argument("name")
    cmd.add_argument("--parameter", required=True)
    cmd.add_argument("--unit", required=True)
    cmd.add_argument("--low-threshold", type=float)
    cmd.add_argument("--high-threshold", type=float)
    cmd = leaf(g, "list", "sensor_list", "list sensors")
    plant_arg(cmd)
    status_filter(cmd, specs.SENSOR_STATUSES)
    cmd = code_leaf(leaf, g, "record", "sensor_record", "record a reading")
    cmd.add_argument("--recorded-at", required=True)
    cmd.add_argument("--value", type=float, required=True)
    cmd.add_argument("--quality", default="good", choices=specs.READING_QUALITIES)
    cmd = code_leaf(leaf, g, "evaluate", "sensor_evaluate", "threshold evaluation")
    cmd.add_argument("--since")
    cmd.add_argument("--until")
    cmd = leaf(g, "summary", "telemetry_summary", "breaching and stale sensors")
    plant_arg(cmd)
    cmd.add_argument("--as-of")
    cmd.add_argument("--stale-hours", type=float, default=24.0)

    g = group("loads", "pollutant load accounting")
    cmd = leaf(g, "report", "loads_report", "influent/effluent mass balance")
    plant_arg(cmd, required=True)
    cmd.add_argument("--parameter", required=True, choices=specs.PARAMETERS)
    cmd.add_argument("--since")
    cmd.add_argument("--until")
