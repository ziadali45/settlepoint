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

from settlepoint import entities, specs
from settlepoint.errors import invalid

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
