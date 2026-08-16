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

from settlepoint import entities, queries, specs
from settlepoint.errors import invalid
from settlepoint.odour_receptors import require_bearing
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
SOURCE_KINDS = tuple(kind for kind in specs.ODOUR_SOURCES if kind != "unknown")
SOURCE_STATUSES = ("active", "mitigated", "retired")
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
SOURCE_TRANSITIONS = {
    "active": ("mitigated", "retired"),
    "mitigated": ("active", "retired"),
    "retired": (),
}
SOURCE_REGISTRY = entities.Registry("odour_sources", "odour source", "odour_source")
SCENARIO_REGISTRY = entities.Registry("odour_scenarios", "odour scenario", "odour_scenario")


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


_SOURCE_LIST = queries.ChoiceList(
    "odour_sources", "plant_code, code", SOURCE_STATUSES, "source_kind", SOURCE_KINDS
)


def list_sources(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    source_kind: str | None = None,
) -> list[Row]:
    return queries.plant_choice_rows(store, _SOURCE_LIST, plant_code, status, source_kind)


set_source_status = entities.status_setter(
    SOURCE_REGISTRY, SOURCE_TRANSITIONS, SOURCE_STATUSES, get_source
)


def create_scenario(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    scenario_name: str,
    scenario_wind_speed_m_s: float,
    scenario_wind_from_deg: float,
    scenario_stability_class: str,
    scenario_frequency_pct: float,
) -> Row:
    """Register one meteorological scenario for screening runs."""
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        SCENARIO_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(scenario_name, "name"),
            "wind_speed_m_s": specs.require_positive(scenario_wind_speed_m_s, "wind_speed_m_s"),
            "wind_from_deg": require_bearing(scenario_wind_from_deg, "wind_from_deg"),
            "stability_class": specs.require_choice(
                scenario_stability_class, STABILITY_CLASSES, "stability_class"
            ),
            "frequency_pct": _pct(scenario_frequency_pct, "frequency_pct"),
            "status": "active",
        },
        get_scenario,
    )


def get_scenario(store: Store, code: str) -> Row:
    scenario = store.fetch_code("odour_scenarios", "odour scenario", code)
    stats = store.query_one_required(
        "SELECT COUNT(*) AS runs, COALESCE(SUM(exceeds_threshold), 0) AS exceeding_runs"
        " FROM odour_dispersion_runs WHERE scenario_code = ?",
        (scenario["code"],),
    )
    return {**scenario, "runs": int(stats["runs"]), "exceeding_runs": int(stats["exceeding_runs"])}


_SCENARIO_LIST = queries.ChoiceList(
    "odour_scenarios", "plant_code, code", SCENARIO_STATUSES, "stability_class", STABILITY_CLASSES
)


def list_scenarios(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    stability_class: str | None = None,
) -> list[Row]:
    return queries.plant_choice_rows(store, _SCENARIO_LIST, plant_code, status, stability_class)
