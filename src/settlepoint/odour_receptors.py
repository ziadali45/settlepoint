"""Sensitive receptors for odour dispersion screening.

A receptor is a place that can be affected (homes, a school, a
hospital) at a stated distance and bearing from the plant, with
the odour threshold that applies there. Sources live in
``odour_dispersion`` and scenarios and screening runs in
``odour_scenarios``; complaint handling stays in ``odour``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, queries, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
RECEPTOR_KINDS = ("residential", "school", "hospital", "commercial", "recreational", "industrial")
RECEPTOR_STATUSES = ("active", "retired")
RECEPTOR_REGISTRY = entities.Registry("odour_receptors", "odour receptor", "odour_receptor")


def require_bearing(value: float, field: str) -> float:
    """A compass bearing: finite, at least 0 and below 360 degrees."""
    checked = specs.require_finite(value, field)
    if not 0.0 <= checked < 360.0:
        raise invalid(field, "must be at least 0 and below 360 degrees")
    return checked


def create_receptor(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    receptor_name: str,
    receptor_kind: str,
    receptor_distance_m: float,
    receptor_bearing_deg: float,
    receptor_threshold_ou_m3: float,
) -> Row:
    """Register one sensitive receptor at a distance and bearing."""
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        RECEPTOR_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(receptor_name, "name"),
            "receptor_kind": specs.require_choice(receptor_kind, RECEPTOR_KINDS, "receptor_kind"),
            "distance_m": specs.require_positive(receptor_distance_m, "distance_m"),
            "bearing_deg": require_bearing(receptor_bearing_deg, "bearing_deg"),
            "threshold_ou_m3": specs.require_positive(receptor_threshold_ou_m3, "threshold_ou_m3"),
            "status": "active",
        },
        get_receptor,
    )


def get_receptor(store: Store, code: str) -> Row:
    receptor = store.fetch_code("odour_receptors", "odour receptor", code)
    stats = store.query_one_required(
        "SELECT COUNT(*) AS runs,"
        " COALESCE(SUM(exceeds_threshold), 0) AS exceeding_runs,"
        " MAX(predicted_ou_m3) AS worst_predicted_ou_m3,"
        " MAX(odour_hours_pct) AS worst_odour_hours_pct"
        " FROM odour_dispersion_runs WHERE receptor_code = ?",
        (receptor["code"],),
    )
    return {
        **receptor,
        "runs": int(stats["runs"]),
        "exceeding_runs": int(stats["exceeding_runs"]),
        "worst_predicted_ou_m3": stats["worst_predicted_ou_m3"],
        "worst_odour_hours_pct": stats["worst_odour_hours_pct"],
    }


_RECEPTOR_LIST = queries.ChoiceList(
    "odour_receptors",
    "plant_code, distance_m, code",
    RECEPTOR_STATUSES,
    "receptor_kind",
    RECEPTOR_KINDS,
)


def list_receptors(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    receptor_kind: str | None = None,
) -> list[Row]:
    return queries.plant_choice_rows(store, _RECEPTOR_LIST, plant_code, status, receptor_kind)
