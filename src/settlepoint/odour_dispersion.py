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
from settlepoint.errors import conflict, duplicate, invalid, not_found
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
            "wind_from_deg": _bearing(scenario_wind_from_deg, "wind_from_deg"),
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


def list_scenarios(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    stability_class: str | None = None,
) -> list[Row]:
    filters = specs.code_status_filters(
        "plant_code", plant_code, "plant", status, SCENARIO_STATUSES
    )
    filters["stability_class"] = specs.optional_choice(
        stability_class, STABILITY_CLASSES, "stability_class"
    )
    return store.list_rows("odour_scenarios", "plant_code, code", filters)


_RUN_SELECT = (
    "SELECT r.*, s.name AS source_name, s.source_kind, s.emission_rate_ou_s,"
    " rec.name AS receptor_name, rec.receptor_kind, rec.distance_m, rec.bearing_deg,"
    " sc.name AS scenario_name, sc.wind_speed_m_s, sc.wind_from_deg, sc.stability_class"
    " FROM odour_dispersion_runs r"
    " JOIN odour_sources s ON s.code = r.source_code"
    " JOIN odour_receptors rec ON rec.code = r.receptor_code"
    " JOIN odour_scenarios sc ON sc.code = r.scenario_code"
)


def _run_payload(row: Row) -> Row:
    return {
        **row,
        "exceeds_threshold": bool(row["exceeds_threshold"]),
        "headroom_ou_m3": round(float(row["threshold_ou_m3"]) - float(row["predicted_ou_m3"]), 4),
    }


def run_dispersion(
    store: Store,
    actor: str | None,
    code: str,
    source_code: str,
    receptor_code: str,
    scenario_code: str,
    run_on: str,
) -> Row:
    """Run the screening plume for one source/receptor/scenario.

    All three must share one plant and be unretired; threshold and
    frequency are snapshotted so later edits cannot rewrite it.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(run_on, "run_on")
    with store.transaction():
        source = get_source(store, source_code)
        receptor = get_receptor(store, receptor_code)
        scenario = get_scenario(store, scenario_code)
        plants = {source["plant_code"], receptor["plant_code"], scenario["plant_code"]}
        if len(plants) != 1:
            raise invalid("receptor", "source, receptor and scenario must share one plant")
        for label, entity in (("source", source), ("receptor", receptor), ("scenario", scenario)):
            if entity["status"] == "retired":
                raise conflict(f"a retired {label} cannot be modelled")
        if store.exists("odour_dispersion_runs", code):
            raise duplicate("odour dispersion run", code)
        alignment = alignment_factor(
            float(scenario["wind_from_deg"]), float(receptor["bearing_deg"])
        )
        predicted, sigma_y, sigma_z = predict(
            float(source["emission_rate_ou_s"]),
            float(scenario["wind_speed_m_s"]),
            float(receptor["distance_m"]),
            float(source["stack_height_m"]),
            str(scenario["stability_class"]),
            alignment,
        )
        h2s_mg_m3, _, _ = predict(
            float(source["h2s_mg_s"]),
            float(scenario["wind_speed_m_s"]),
            float(receptor["distance_m"]),
            float(source["stack_height_m"]),
            str(scenario["stability_class"]),
            alignment,
        )
        threshold, frequency = float(receptor["threshold_ou_m3"]), float(scenario["frequency_pct"])
        store.insert_row(
            "odour_dispersion_runs",
            {
                "code": code,
                "plant_code": source["plant_code"],
                "source_code": source["code"],
                "receptor_code": receptor["code"],
                "scenario_code": scenario["code"],
                "run_on": day.isoformat(),
                "sigma_y_m": round(sigma_y, 4),
                "sigma_z_m": round(sigma_z, 4),
                "alignment": alignment,
                "predicted_ou_m3": round(predicted, 4),
                "predicted_h2s_ug_m3": round(h2s_mg_m3 * 1000.0, 4),
                "threshold_ou_m3": threshold,
                "frequency_pct": frequency,
                "odour_hours_pct": odour_hours_pct(predicted, threshold, frequency),
                "exceeds_threshold": 1 if predicted > threshold else 0,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "run", "odour_dispersion_run", code, str(source["code"]))
    row = store.query_one_required(_RUN_SELECT + " WHERE r.code = ?", (code,))
    return _run_payload(row)


def get_run(store: Store, code: str) -> Row:
    row = store.query_one(_RUN_SELECT + " WHERE r.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("odour dispersion run", specs.require_code(code))
    return _run_payload(row)


def list_runs(
    store: Store,
    plant_code: str | None = None,
    source_code: str | None = None,
    receptor_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    source = specs.optional_code(source_code, "source")
    receptor = specs.optional_code(receptor_code, "receptor")
    window = specs.optional_date_range(since, until)
    rows = store.query_all(
        _RUN_SELECT + " WHERE (? IS NULL OR r.plant_code = ?)"
        " AND (? IS NULL OR r.source_code = ?) AND (? IS NULL OR r.receptor_code = ?)"
        " AND (? IS NULL OR r.run_on >= ?) AND (? IS NULL OR r.run_on <= ?)"
        " ORDER BY r.run_on DESC, r.code",
        (plant, plant, source, source, receptor, receptor, *window),
    )
    return [_run_payload(row) for row in rows]


def create_mitigation(
    store: Store,
    actor: str | None,
    code: str,
    source_code: str,
    mitigation_kind: str,
    mitigation_efficiency_pct: float,
    *,
    mitigation_cost: str = "0",
    mitigation_installed_on: str | None = None,
    mitigation_status: str = "planned",
) -> Row:
    """Register a cover/scrubber/etc. against one emission source."""
    installed = (
        specs.parse_date(mitigation_installed_on, "installed_on").isoformat()
        if mitigation_installed_on
        else None
    )
    status = specs.require_choice(mitigation_status, MITIGATION_STATUSES, "status")
    if status == "active" and installed is None:
        raise invalid("installed_on", "an active mitigation states when it was installed")
    return entities.create_child_entity(
        store,
        require_actor(actor),
        MITIGATION_REGISTRY,
        specs.require_code(code),
        get_source,
        source_code,
        "source_code",
        {
            "kind": specs.require_choice(mitigation_kind, MITIGATION_KINDS, "kind"),
            "efficiency_pct": _pct(mitigation_efficiency_pct, "efficiency_pct"),
            "cost_cents": specs.parse_money_cents(mitigation_cost, "cost"),
            "installed_on": installed,
            "status": status,
        },
        get_mitigation,
        audit_prefix="source",
    )


def get_mitigation(store: Store, code: str) -> Row:
    row = store.fetch_code("odour_mitigations", "odour mitigation", code)
    return {**row, "cost": specs.format_money(int(row["cost_cents"]))}


def list_mitigations(
    store: Store, source_code: str | None = None, status: str | None = None
) -> list[Row]:
    source = specs.optional_code(source_code, "source")
    checked = specs.optional_choice(status, MITIGATION_STATUSES, "status")
    rows = store.query_all(
        "SELECT m.*, s.plant_code, s.name AS source_name FROM odour_mitigations m"
        " JOIN odour_sources s ON s.code = m.source_code"
        " WHERE (? IS NULL OR m.source_code = ?) AND (? IS NULL OR m.status = ?)"
        " ORDER BY s.plant_code, m.source_code, m.code",
        (source, source, checked, checked),
    )
    return [{**row, "cost": specs.format_money(int(row["cost_cents"]))} for row in rows]


set_mitigation_status = entities.status_setter(
    MITIGATION_REGISTRY, MITIGATION_TRANSITIONS, MITIGATION_STATUSES, get_mitigation
)


def compare_mitigation(store: Store, run_code: str, mitigation_code: str) -> Row:
    """Before/after for one run if a mitigation were applied.

    The mitigation must belong to the run's source; efficiency
    scales both odour and H2S predictions linearly, and the
    odour-hour estimate is recomputed at the reduced level.
    """
    run = get_run(store, run_code)
    mitigation = get_mitigation(store, mitigation_code)
    if mitigation["source_code"] != run["source_code"]:
        raise invalid("mitigation", "mitigation belongs to another source")
    efficiency = float(mitigation["efficiency_pct"])
    remaining = 1.0 - efficiency / 100.0
    after = round(float(run["predicted_ou_m3"]) * remaining, 4)
    after_h2s = round(float(run["predicted_h2s_ug_m3"]) * remaining, 4)
    threshold = float(run["threshold_ou_m3"])
    return {
        "run_code": run["code"],
        "mitigation_code": mitigation["code"],
        "kind": mitigation["kind"],
        "efficiency_pct": efficiency,
        "cost_cents": int(mitigation["cost_cents"]),
        "cost": mitigation["cost"],
        "before_ou_m3": run["predicted_ou_m3"],
        "after_ou_m3": after,
        "reduction_ou_m3": round(float(run["predicted_ou_m3"]) - after, 4),
        "before_h2s_ug_m3": run["predicted_h2s_ug_m3"],
        "after_h2s_ug_m3": after_h2s,
        "threshold_ou_m3": threshold,
        "exceeds_before": bool(run["exceeds_threshold"]),
        "exceeds_after": after > threshold,
        "odour_hours_before_pct": run["odour_hours_pct"],
        "odour_hours_after_pct": odour_hours_pct(after, threshold, float(run["frequency_pct"])),
    }
