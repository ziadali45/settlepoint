"""Argument definitions for dosing optimisation and permit forecasts.

Both areas are analytical: they read trial and lab history and
answer with a fitted curve or a projected breach. They register
together so the process parser stays about daily plant readings.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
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

# Plant/chemical/parameter triple identifying one trial series.
_SERIES = (PLANT_REQUIRED, Arg("--chemical", True), Arg("--parameter", specs.PARAMETERS, True))
_WINDOW = (Arg("--lookback-days", 90), Arg("--horizon-days", 90), AS_OF)
_LIMIT = (
    Arg("--parameter", specs.PARAMETERS, True),
    Arg("--averaging", specs.AVERAGING_PERIODS, "daily"),
    *_WINDOW,
)

_DOSE_OPT = CommandGroup(
    "dose-opt",
    "chemical dosing optimisation from trials",
    command(
        "trial-add",
        "record a dose-response trial",
        CODE,
        *_SERIES,
        Arg("--on-date", True),
        Arg("--dose-mg-l", float, True),
        Arg("--flow-m3d", float, True),
        Arg("--influent-mg-l", float, True),
        Arg("--effluent-mg-l", float, True),
        Arg("--temperature-c", 15.0),
        Arg("--note", ""),
    ),
    command(
        "trials",
        "list dose-response trials",
        PLANT,
        "--chemical",
        Arg("--parameter", specs.PARAMETERS),
        SINCE,
        UNTIL,
    ),
    command("fit", "fitted dose-response curve", *_SERIES, SINCE, UNTIL),
    command(
        "recommend",
        "dose for a target effluent",
        *_SERIES,
        Arg("--influent-mg-l", float, True),
        Arg("--target-mg-l", float, True),
        Arg("--flow-m3d", float, True),
        Arg("--current-dose-mg-l", float),
        Arg("--temperature-c", float),
    ),
    command("summary", "trial totals and unit cost", *_SERIES, SINCE, UNTIL),
    command("trend", "monthly dose and removal trend", *_SERIES),
    command(
        "compare",
        "rank plants by cost per kg removed",
        Arg("--chemical", True),
        Arg("--parameter", specs.PARAMETERS, True),
        SINCE_REQUIRED,
        UNTIL_REQUIRED,
    ),
)

_PERMIT_FORECAST = CommandGroup(
    "permit-forecast",
    "permit compliance breach forecasting",
    command("forecast", "breach forecast for a limit", CODE, *_LIMIT),
    command("watchlist", "all active limits by risk", PLANT, *_WINDOW),
    command(
        "scenario",
        "load-reduction scenario",
        CODE,
        Arg("--load-reduction-pct", float, True),
        *_LIMIT,
    ),
    command(
        "snapshot-add",
        "freeze a forecast",
        CODE,
        Arg("--permit", True),
        Arg("--load-reduction-pct", 0.0),
        Arg("--note", ""),
        *_LIMIT,
    ),
    command(
        "snapshots", "list forecast snapshots", "--permit", Arg("--parameter", specs.PARAMETERS)
    ),
)


def register_dose(sub: Any, leaf: Leaf, group: Group) -> None:
    register_group(leaf, group, _DOSE_OPT)
    register_group(leaf, group, _PERMIT_FORECAST)
