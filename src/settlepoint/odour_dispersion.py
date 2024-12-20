"""Odour dispersion screening: sources, receptors, scenarios, runs.

Complaint handling stays in ``odour``; this module models where
odour goes before neighbours complain. The screening model is a
ground-level Gaussian plume with total reflection at the surface:

    C = Q / (pi * u * sigma_y * sigma_z)
        * exp(-H^2 / (2 * sigma_z^2)) * alignment

``Q`` is the emission rate (ou/s, so ``C`` is ou/m3; the same
factor applied to an H2S rate in mg/s gives mg/m3, reported in
ug/m3), ``u`` wind speed, ``H`` release height and ``x`` the
receptor distance. Dispersion widths grow linearly with distance,
``sigma_y = a_y * x`` and ``sigma_z = a_z * x``, with the
stability-class coefficients in ``STABILITY_COEFFICIENTS``.
``alignment`` is ``cos(delta)^2`` where ``delta`` is the angle
between the plume travel direction (wind-from + 180 degrees) and
the receptor bearing, and zero when the receptor is upwind
(``delta`` over 90 degrees). It is a screening estimate for
ranking sources and mitigations, not a regulatory dispersion
study: no terrain, building downwash or chemistry is modelled.

Odour-hour exceedance is estimated from the scenario frequency
(the share of hours that weather occurs): when the predicted
concentration exceeds the receptor threshold, the exceeding
share of those hours is ``frequency * (1 - threshold / C)``,
so a prediction at twice the threshold exceeds for half the
scenario hours and one at the threshold for none.
"""

from __future__ import annotations

import math
from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
SOURCE_KINDS = tuple(kind for kind in specs.ODOUR_SOURCES if kind != "unknown")
SOURCE_STATUSES = ("active", "mitigated", "retired")
RECEPTOR_KINDS = ("residential", "school", "hospital", "commercial", "recreational", "industrial")
RECEPTOR_STATUSES = ("active", "retired")
SCENARIO_STATUSES = ("active", "retired")
STABILITY_CLASSES = ("a", "b", "c", "d", "e", "f")
# (a_y, a_z): sigma = a * distance, unstable air (a) spreads widest.
STABILITY_COEFFICIENTS: dict[str, tuple[float, float]] = {
    "a": (0.32, 0.24),
    "b": (0.24, 0.18),
    "c": (0.18, 0.12),
    "d": (0.12, 0.08),
    "e": (0.08, 0.05),
    "f": (0.05, 0.03),
}
MITIGATION_KINDS = ("cover", "scrubber", "biofilter", "chemical_dosing", "enclosure")
MITIGATION_STATUSES = ("planned", "active", "retired")
SOURCE_TRANSITIONS = {
    "active": ("mitigated", "retired"),
    "mitigated": ("active", "retired"),
    "retired": (),
}
MITIGATION_TRANSITIONS = {"planned": ("active", "retired"), "active": ("retired",), "retired": ()}
SOURCE_REGISTRY = entities.Registry("odour_sources", "odour source", "odour_source")
RECEPTOR_REGISTRY = entities.Registry("odour_receptors", "odour receptor", "odour_receptor")
SCENARIO_REGISTRY = entities.Registry("odour_scenarios", "odour scenario", "odour_scenario")
MITIGATION_REGISTRY = entities.Registry("odour_mitigations", "odour mitigation", "odour_mitigation")


def _bearing(value: float, field: str) -> float:
    checked = specs.require_finite(value, field)
    if not 0.0 <= checked < 360.0:
        raise invalid(field, "must be at least 0 and below 360 degrees")
    return checked


def _pct(value: float, field: str) -> float:
    checked = specs.require_non_negative(value, field)
    if checked > 100.0:
        raise invalid(field, "must be at most 100")
    return checked


def alignment_factor(wind_from_deg: float, receptor_bearing_deg: float) -> float:
    """Cosine-squared alignment of plume travel with the receptor."""
    travel = (wind_from_deg + 180.0) % 360.0
    delta = abs((travel - receptor_bearing_deg + 180.0) % 360.0 - 180.0)
    if delta > 90.0:
        return 0.0
    return round(math.cos(math.radians(delta)) ** 2, 6)


def predict(
    emission_rate: float,
    wind_speed_m_s: float,
    distance_m: float,
    stack_height_m: float,
    stability_class: str,
    alignment: float,
) -> tuple[float, float, float]:
    """Return (concentration, sigma_y, sigma_z) for one plume.

    Concentration carries the emission rate's units per cubic
    metre: ou/s in gives ou/m3 out, mg/s in gives mg/m3 out.
    """
    a_y, a_z = STABILITY_COEFFICIENTS[stability_class]
    sigma_y = a_y * distance_m
    sigma_z = a_z * distance_m
    centreline = emission_rate / (math.pi * wind_speed_m_s * sigma_y * sigma_z)
    height_factor = math.exp(-(stack_height_m**2) / (2.0 * sigma_z**2))
    return centreline * height_factor * alignment, sigma_y, sigma_z


def odour_hours_pct(predicted: float, threshold: float, frequency_pct: float) -> float:
    """Estimated share of all hours above the receptor threshold."""
    if predicted <= threshold:
        return 0.0
    return round(frequency_pct * (1.0 - threshold / predicted), 4)


def create_source(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    source_name: str,
    source_kind: str,
    source_emission_rate_ou_s: float,
    source_area_m2: float,
    *,
    source_h2s_mg_s: float = 0.0,
    source_stack_height_m: float = 0.0,
) -> Row:
    """Register one emission source with its odour and H2S rates."""
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        SOURCE_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(source_name, "name"),
            "source_kind": specs.require_choice(source_kind, SOURCE_KINDS, "source_kind"),
            "emission_rate_ou_s": specs.require_positive(
                source_emission_rate_ou_s, "emission_rate_ou_s"
            ),
            "h2s_mg_s": specs.require_non_negative(source_h2s_mg_s, "h2s_mg_s"),
            "stack_height_m": specs.require_non_negative(source_stack_height_m, "stack_height_m"),
            "area_m2": specs.require_positive(source_area_m2, "area_m2"),
            "status": "active",
        },
        get_source,
    )


def get_source(store: Store, code: str) -> Row:
    source = store.fetch_code("odour_sources", "odour source", code)
    stats = store.query_one_required(
        "SELECT (SELECT COUNT(*) FROM odour_dispersion_runs r WHERE r.source_code = s.code)"
        " AS runs,"
        " (SELECT COUNT(*) FROM odour_dispersion_runs r WHERE r.source_code = s.code"
        " AND r.exceeds_threshold = 1) AS exceeding_runs,"
        " (SELECT COUNT(*) FROM odour_complaints c WHERE c.plant_code = s.plant_code"
        " AND c.source = s.source_kind AND c.status IN ('open', 'investigating'))"
        " AS open_complaints,"
        " (SELECT COUNT(*) FROM odour_mitigations m WHERE m.source_code = s.code"
        " AND m.status = 'active') AS active_mitigations"
        " FROM odour_sources s WHERE s.code = ?",
        (source["code"],),
    )
    return {**source, **{key: int(stats[key]) for key in stats}}


def list_sources(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    source_kind: str | None = None,
) -> list[Row]:
    filters = specs.code_status_filters("plant_code", plant_code, "plant", status, SOURCE_STATUSES)
    filters["source_kind"] = specs.optional_choice(source_kind, SOURCE_KINDS, "source_kind")
    return store.list_rows("odour_sources", "plant_code, code", filters)


set_source_status = entities.status_setter(
    SOURCE_REGISTRY, SOURCE_TRANSITIONS, SOURCE_STATUSES, get_source
)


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
            "bearing_deg": _bearing(receptor_bearing_deg, "bearing_deg"),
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


def list_receptors(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    receptor_kind: str | None = None,
) -> list[Row]:
    filters = specs.code_status_filters(
        "plant_code", plant_code, "plant", status, RECEPTOR_STATUSES
    )
    filters["receptor_kind"] = specs.optional_choice(receptor_kind, RECEPTOR_KINDS, "receptor_kind")
    return store.list_rows("odour_receptors", "plant_code, distance_m, code", filters)
