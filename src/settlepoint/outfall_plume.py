"""Effluent plume and dilution observations at an outfall.

An observation measures the achieved initial dilution at the
edge of the mixing zone under stated tide and current
conditions, by a stated method. The verdict is against the
outfall's consent minimum dilution factor: compliant at or
above it, with the ratio to the consent floor reported so a
near miss is visible before it becomes a breach. Slack-water
observations are flagged because dilution measured with no
tidal current is the worst case, not a typical one.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, entity_readings, outfall, queries, specs
from settlepoint.errors import conflict
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
TIDE_STATES = ("high_water", "ebb", "low_water", "flood", "slack")
PLUME_METHODS = ("dye_tracer", "drogue", "adcp", "conductivity", "model")
# Dilution below this multiple of the consent floor is a watch
# result: compliant today, one blocked port from a breach.
DILUTION_WATCH_RATIO = 1.25
PLUME_REGISTRY = entities.Registry("plume_observations", "plume observation", "plume_observation")

_SELECT = (
    "SELECT p.*, o.plant_code, o.min_dilution_factor,"
    " o.receiving_water FROM plume_observations p"
    " JOIN outfalls o ON o.code = p.outfall_code"
)


def plume_verdict(observation: Row) -> Row:
    """Dilution against the consent floor for one observation."""
    measured = float(observation["measured_dilution"])
    floor = float(observation["min_dilution_factor"])
    ratio = round(measured / floor, 4)
    problems = []
    if measured < floor:
        problems.append("dilution_below_consent")
    return {
        "dilution_ratio_to_consent": ratio,
        "dilution_margin": round(measured - floor, 4),
        "watch": floor <= measured < floor * DILUTION_WATCH_RATIO,
        "slack_water": observation["tide_state"] == "slack",
        "model": outfall.MODEL,
        **entity_readings.verdict_fields(problems),
    }


def _dress(observation: Row) -> Row:
    return {**observation, **plume_verdict(observation)}


def get_observation(store: Store, code: str) -> Row:
    observation = queries.code_row(store, _SELECT + " WHERE p.code = ?", "plume observation", code)
    return _dress(observation)


def create_observation(
    store: Store,
    actor: str | None,
    code: str,
    outfall_code: str,
    plume_observed_on: str,
    plume_tide_state: str,
    plume_method: str,
    plume_measured_dilution: float,
    *,
    plume_effluent_flow_m3d: float = 0.0,
    plume_current_speed_m_s: float = 0.0,
    plume_mixing_zone_distance_m: float = 0.0,
) -> Row:
    """Record one plume observation against a live outfall."""
    values = {
        "observed_on": specs.parse_date(plume_observed_on, "observed_on").isoformat(),
        "tide_state": specs.require_choice(plume_tide_state, TIDE_STATES, "tide_state"),
        "method": specs.require_choice(plume_method, PLUME_METHODS, "method"),
        "effluent_flow_m3d": specs.require_non_negative(
            plume_effluent_flow_m3d, "effluent_flow_m3d"
        ),
        "current_speed_m_s": specs.require_non_negative(
            plume_current_speed_m_s, "current_speed_m_s"
        ),
        "measured_dilution": specs.require_positive(plume_measured_dilution, "measured_dilution"),
        "mixing_zone_distance_m": specs.require_non_negative(
            plume_mixing_zone_distance_m, "mixing_zone_distance_m"
        ),
    }

    def _live(parent: Row) -> None:
        if parent["status"] == "decommissioned":
            raise conflict(f"outfall {parent['code']} is decommissioned")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        PLUME_REGISTRY,
        specs.require_code(code),
        outfall.get_outfall,
        outfall_code,
        "outfall_code",
        values,
        get_observation,
        audit_prefix="outfall",
        check=_live,
    )


def list_observations(
    store: Store,
    outfall_code: str | None = None,
    plant_code: str | None = None,
    tide_state: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    outfall_filter = specs.optional_code(outfall_code, "outfall")
    plant = specs.optional_code(plant_code, "plant")
    tide = specs.optional_choice(tide_state, TIDE_STATES, "tide_state")
    rows = queries.dated_rows(
        store,
        _SELECT + " WHERE (? IS NULL OR p.outfall_code = ?) AND (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR p.tide_state = ?)"
        " AND (? IS NULL OR p.observed_on >= ?) AND (? IS NULL OR p.observed_on <= ?)"
        " ORDER BY p.observed_on, p.outfall_code, p.code",
        [outfall_filter, plant, tide],
        since,
        until,
    )
    return [_dress(row) for row in rows]
