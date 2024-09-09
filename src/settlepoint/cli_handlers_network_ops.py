"""Handlers for sewer flushing and standby fuel commands.

Each row maps a handler name to (domain function, negative
predicate or payload key or None, space-separated positional
argument names, keyword argument names). Negative answers
exit 1; see ``cli_support``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from settlepoint import flushing
from settlepoint.cli_support import Handler, call, call_negative

_Spec = tuple[Callable[..., Any], "str | Callable[[Any], bool] | None", str, dict[str, str]]

_SPECS: dict[str, _Spec] = {
    "flushing_route_add": (
        flushing.create_route,
        None,
        "actor code catchment name interval_days target_velocity_m_s crew_size",
        {"criticality": "criticality"},
    ),
    "flushing_routes": (flushing.list_routes, None, "catchment status", {}),
    "flushing_route_show": (flushing.get_route, None, "code", {}),
    "flushing_route_status": (flushing.set_route_status, None, "actor code status", {}),
    "flushing_segment_add": (flushing.add_segment, None, "actor code route pipe sequence_no", {}),
    "flushing_segments": (flushing.route_segments, None, "route", {}),
    "flushing_sediment_add": (
        flushing.record_sediment,
        lambda r: bool(r["problems"]),
        "actor code pipe on_date depth_mm grade method",
        {"note": "note"},
    ),
    "flushing_sediment": (flushing.list_sediment, None, "pipe since until", {}),
}


def _build(specs: dict[str, _Spec]) -> dict[str, Handler]:
    handlers: dict[str, Handler] = {}
    for name, (fn, negative, names, kw_names) in specs.items():
        if negative is None:
            handlers[name] = call(fn, *names.split(), **kw_names)
        else:
            handlers[name] = call_negative(fn, negative, *names.split(), **kw_names)
    return handlers


NETWORK_OPS_HANDLERS: dict[str, Handler] = _build(_SPECS)
