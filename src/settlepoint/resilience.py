"""Asset criticality, climate exposure and adaptation options.

Criticality is scored on a documented 5x5 matrix: consequence and
likelihood each run 1 (negligible / rare) to 5 (catastrophic /
almost certain), the risk score is their product (1-25), and the
band is low up to 4, moderate up to 9, high up to 16 and extreme
above that. Asset condition grading stays in ``condition`` and
flood defence freeboard in ``flood``; this module owns the
forward-looking climate risk view of a plant or one of its assets.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import entities, plants, specs
from settlepoint.errors import conflict, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
ASSESSMENT_STATUSES = ("current", "superseded")
RISK_BANDS = ("low", "moderate", "high", "extreme")
HAZARDS = ("flood", "heat", "drought", "storm_surge")
SCENARIOS = ("current", "2030", "2050")
OPTION_KINDS = (
    "barrier",
    "raise",
    "relocate",
    "cooling",
    "backup_power",
    "drainage",
    "redundancy",
    "other",
)
OPTION_STATUSES = ("proposed", "approved", "funded", "implemented", "rejected")
OPTION_TRANSITIONS = {
    "proposed": ("approved", "rejected"),
    "approved": ("funded", "rejected"),
    "funded": ("implemented", "rejected"),
    "implemented": (),
    "rejected": (),
}
ASSESSMENT_REGISTRY = entities.Registry(
    "resilience_assessments", "resilience assessment", "resilience_assessment"
)


def risk_band(score: int) -> str:
    """Band for a 1-25 consequence-by-likelihood product."""
    if score <= 4:
        return "low"
    if score <= 9:
        return "moderate"
    if score <= 16:
        return "high"
    return "extreme"


def residual_score(score: int, reduction_pct: float) -> float:
    """Risk left after an adaptation option, exact to two decimals."""
    exact = Decimal(score) * (Decimal(100) - Decimal(str(reduction_pct))) / Decimal(100)
    return float(exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _checked_asset(store: Store, plant_code: str, asset_code: str | None) -> str | None:
    if asset_code is None:
        return None
    asset = store.fetch_code("assets", "asset", asset_code)
    if asset["plant_code"] != plant_code:
        raise invalid("asset", "asset belongs to another plant")
    if asset["status"] == "retired":
        raise conflict(f"asset {asset['code']} is retired")
    return str(asset["code"])


def create_assessment(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    assessed_on: str,
    consequence: int,
    likelihood: int,
    *,
    asset_code: str | None = None,
    basis: str = "",
) -> Row:
    """Score one plant or asset; the prior current score is superseded."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(assessed_on, "assessed_on").isoformat()
    cons = specs.require_int_between(consequence, "consequence", 1, 5)
    like = specs.require_int_between(likelihood, "likelihood", 1, 5)
    score = cons * like
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        asset = _checked_asset(store, str(plant["code"]), asset_code)
        store.execute(
            "UPDATE resilience_assessments SET status = 'superseded'"
            " WHERE plant_code = ? AND COALESCE(asset_code, '') = COALESCE(?, '')"
            " AND status = 'current'",
            (plant["code"], asset),
        )
        return entities.create_entity(
            store,
            actor,
            ASSESSMENT_REGISTRY,
            code,
            {
                "plant_code": plant["code"],
                "asset_code": asset,
                "assessed_on": day,
                "consequence": cons,
                "likelihood": like,
                "risk_score": score,
                "risk_band": risk_band(score),
                "status": "current",
                "basis": specs.optional_text(basis, "basis"),
            },
            get_assessment,
            audit_detail=f"plant={plant['code']} score={score}",
        )


_ASSESSMENT_SELECT = (
    "SELECT a.*, p.name AS plant_name, ast.name AS asset_name,"
    " ast.criticality AS asset_criticality,"
    " (SELECT COUNT(*) FROM adaptation_options o"
    "  WHERE o.assessment_code = a.code) AS options,"
    " (SELECT COUNT(*) FROM adaptation_options o"
    "  WHERE o.assessment_code = a.code AND o.status = 'implemented')"
    "  AS implemented_options"
    " FROM resilience_assessments a JOIN plants p ON p.code = a.plant_code"
    " LEFT JOIN assets ast ON ast.code = a.asset_code"
)


def get_assessment(store: Store, code: str) -> Row:
    row = store.query_one(_ASSESSMENT_SELECT + " WHERE a.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("resilience assessment", specs.require_code(code))
    return row

