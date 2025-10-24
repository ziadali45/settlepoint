"""Whole-effluent toxicity (WET) testing programmes and results.

Each plant runs stated programmes: one test species, one kind
(acute or chronic), one endpoint, a testing interval, and a
permit-style limit in toxic units. A test records the sample and
its bench conditions; its dilution series (effluent percentages
with replicate mean/SD responses, the 0% row being the control)
is judged here, never in the CLI.

Stated model, repeated in every evaluation payload: inhibition
is the response shortfall against the control mean, in percent.
The LC50 (survival endpoint) or EC50 (reproduction/growth) is
the effluent percentage at 50% inhibition, linearly interpolated
in effluent-percent space between the bracketing dilutions (the
control anchors 0% effluent at 0% inhibition); when 50%
inhibition is never reached it is reported as not reached, not
extrapolated. Acute toxic units TUa = 100 / LC50 (or EC50);
chronic toxic units TUc = 100 / NOEC. A dilution is
significantly affected when inhibition is at least 20% and the
mean shortfall exceeds twice the standard error of the
difference; NOEC is the highest tested percentage not
significantly affected and LOEC the lowest that is. A test is
invalid -- reported, never silently dropped -- when control
survival is below the programme minimum, control response CV
exceeds 30%, dissolved oxygen is below 4 mg/L, temperature is
outside 20-26 C, or pH is outside 6-9.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, entity_shapes, specs
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
TEST_KINDS = ("acute", "chronic")
ENDPOINTS = ("survival", "reproduction", "growth")
PROGRAMME_STATUSES = ("active", "suspended", "retired")
PROGRAMME_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("suspended", "retired"),
    "suspended": ("active", "retired"),
    "retired": (),
}
TEST_STATUSES = ("recorded", "voided")
# species -> {test kind: endpoints that species is run for}
SPECIES: dict[str, dict[str, tuple[str, ...]]] = {
    "daphnia_magna": {"acute": ("survival",)},
    "ceriodaphnia_dubia": {"chronic": ("survival", "reproduction")},
    "pimephales_promelas": {"acute": ("survival",), "chronic": ("survival", "growth")},
    "mysidopsis_bahia": {"acute": ("survival",), "chronic": ("survival", "reproduction", "growth")},
    "selenastrum_capricornutum": {"chronic": ("growth",)},
    "chironomus_riparius": {"chronic": ("survival", "growth")},
}
CONTROL_CV_MAX_PCT = 30.0
DISSOLVED_OXYGEN_MIN_MG_L = 4.0
TEMPERATURE_MIN_C = 20.0
TEMPERATURE_MAX_C = 26.0
PH_MIN = 6.0
PH_MAX = 9.0
SIGNIFICANCE_INHIBITION_PCT = 20.0
SIGNIFICANCE_SE_MULTIPLE = 2.0
MIN_EFFLUENT_DILUTIONS = 3
WATCH_FRACTION = 0.8
MODEL = (
    "inhibition vs control mean; LC50/EC50 by linear interpolation"
    " in effluent-percent space at 50% inhibition; TUa=100/LC50,"
    " TUc=100/NOEC; significant at >=20% inhibition and shortfall"
    " >2x standard error of the difference"
)
PROGRAMME_REGISTRY = entities.Registry(
    "toxicity_programmes", "toxicity programme", "toxicity_programme"
)
TEST_REGISTRY = entities.Registry("toxicity_tests", "toxicity test", "toxicity_test")


def species_catalogue() -> Row:
    """The species register: which kinds/endpoints each species runs."""
    return {
        "species": [
            {
                "species": name,
                "kinds": [
                    {"test_kind": kind, "endpoints": list(endpoints)}
                    for kind, endpoints in sorted(kinds.items())
                ],
            }
            for name, kinds in sorted(SPECIES.items())
        ],
        "test_kinds": list(TEST_KINDS),
        "endpoints": list(ENDPOINTS),
        "model": MODEL,
        "partial": False,
    }


def _check_species(species: str, test_kind: str, endpoint: str) -> tuple[str, str, str]:
    checked_species = specs.require_choice(species, tuple(SPECIES), "species")
    checked_kind = specs.require_choice(test_kind, TEST_KINDS, "test_kind")
    checked_endpoint = specs.require_choice(endpoint, ENDPOINTS, "endpoint")
    allowed = SPECIES[checked_species].get(checked_kind, ())
    if checked_endpoint not in allowed:
        raise invalid(
            "endpoint", f"{checked_species} is not run as {checked_kind} {checked_endpoint}"
        )
    return checked_species, checked_kind, checked_endpoint


def create_programme(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    programme_name: str,
    programme_species: str,
    programme_test_kind: str,
    programme_endpoint: str,
    programme_interval_days: int,
    programme_tu_limit: float,
    *,
    programme_control_min_survival_pct: float = 90.0,
) -> Row:
    """Register one WET programme at a plant, active immediately."""
    species, test_kind, endpoint = _check_species(
        programme_species, programme_test_kind, programme_endpoint
    )
    control_min = specs.require_positive_at_most(
        programme_control_min_survival_pct, "control_min_survival_pct", 100.0
    )
    return entities.create_plant_entity(
        store,
        require_actor(actor),
        PROGRAMME_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(programme_name, "name"),
            "species": species,
            "test_kind": test_kind,
            "endpoint": endpoint,
            "interval_days": specs.require_whole(programme_interval_days, "interval_days", 1, 3650),
            "tu_limit": specs.require_positive(programme_tu_limit, "tu_limit"),
            "control_min_survival_pct": control_min,
            "status": "active",
        },
        get_programme,
    )


_LATEST_TEST = (
    entity_shapes.LatestSpec("test", "toxicity_tests", "programme_code", ("sampled_on", "code")),
)


def _dress_programme(programme: Row, latest: entity_shapes.Latest) -> Row:
    test = latest["test"]
    return {
        **programme,
        "latest_test_code": test["code"] if test else None,
        "latest_sampled_on": test["sampled_on"] if test else None,
        "latest_test_status": test["status"] if test else None,
    }


def _test_counts(store: Store) -> dict[str, int]:
    return {
        str(row["programme_code"]): int(row["tests"])
        for row in store.query_all(
            "SELECT programme_code, COUNT(*) AS tests FROM toxicity_tests GROUP BY programme_code"
        )
    }


def get_programme(store: Store, code: str) -> Row:
    programme = store.fetch_code("toxicity_programmes", "toxicity programme", code)
    dressed = entity_shapes.dress_entity(store, programme, _LATEST_TEST, _dress_programme)
    return {**dressed, "tests": _test_counts(store).get(str(programme["code"]), 0)}


def list_programmes(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[Row]:
    programmes = entity_shapes.list_plant_entities(
        store,
        "toxicity_programmes",
        PROGRAMME_STATUSES,
        _dress_programme,
        _LATEST_TEST,
        plant_code,
        status,
    )
    counts = _test_counts(store)
    return [{**p, "tests": counts.get(str(p["code"]), 0)} for p in programmes]


set_programme_status = entities.status_setter(
    PROGRAMME_REGISTRY, PROGRAMME_TRANSITIONS, PROGRAMME_STATUSES, get_programme
)


def set_programme_limit(
    store: Store,
    actor: str | None,
    code: str,
    programme_tu_limit: float,
    programme_control_min_survival_pct: float,
) -> Row:
    """Restate a programme's TU limit and control-survival minimum."""
    actor = require_actor(actor)
    tu_limit = specs.require_positive(programme_tu_limit, "tu_limit")
    control_min = specs.require_positive_at_most(
        programme_control_min_survival_pct, "control_min_survival_pct", 100.0
    )
    with store.transaction():
        programme = get_programme(store, code)
        if programme["status"] == "retired":
            raise conflict(f"toxicity programme {programme['code']} is retired")
        store.execute(
            "UPDATE toxicity_programmes SET tu_limit = ?,"
            " control_min_survival_pct = ? WHERE code = ?",
            (tu_limit, control_min, programme["code"]),
        )
        store.audit(
            actor, "limit", "toxicity_programme", str(programme["code"]), f"tu_limit={tu_limit:g}"
        )
    return get_programme(store, str(programme["code"]))
