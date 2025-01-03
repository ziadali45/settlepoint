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


def list_assessments(
    store: Store,
    plant_code: str | None = None,
    asset_code: str | None = None,
    status: str | None = None,
    band: str | None = None,
) -> list[Row]:
    """Assessments worst-first, optionally scoped to plant or asset."""
    plant = specs.optional_code(plant_code, "plant")
    asset = specs.optional_code(asset_code, "asset")
    checked_status = specs.optional_choice(status, ASSESSMENT_STATUSES, "status")
    checked_band = specs.optional_choice(band, RISK_BANDS, "band")
    return store.query_all(
        _ASSESSMENT_SELECT
        + " WHERE (? IS NULL OR a.plant_code = ?) AND (? IS NULL OR a.asset_code = ?)"
        " AND (? IS NULL OR a.status = ?) AND (? IS NULL OR a.risk_band = ?)"
        " ORDER BY a.risk_score DESC, a.assessed_on DESC, a.code",
        (plant, plant, asset, asset, checked_status, checked_status, checked_band, checked_band),
    )


EXPOSURE_LABELS = {1: "minimal", 2: "low", 3: "moderate", 4: "high", 5: "severe"}


def _exposure_payload(row: Row) -> Row:
    return {**row, "level_label": EXPOSURE_LABELS[int(row["exposure_level"])]}


def set_exposure(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    hazard: str,
    scenario: str,
    exposure_level: int,
    assessed_on: str,
    *,
    asset_code: str | None = None,
    note: str = "",
) -> Row:
    """Record or refresh one hazard exposure for a plant or asset scope.

    One row per (plant, asset, hazard, scenario): re-setting the same
    scope updates level, date and note under the original code.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    checked_hazard = specs.require_choice(hazard, HAZARDS, "hazard")
    checked_scenario = specs.require_choice(scenario, SCENARIOS, "scenario")
    level = specs.require_int_between(exposure_level, "exposure_level", 1, 5)
    day = specs.parse_date(assessed_on, "assessed_on").isoformat()
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        asset = _checked_asset(store, str(plant["code"]), asset_code)
        existing = store.query_one(
            "SELECT * FROM climate_exposures WHERE plant_code = ?"
            " AND COALESCE(asset_code, '') = COALESCE(?, '')"
            " AND hazard = ? AND scenario = ?",
            (plant["code"], asset, checked_hazard, checked_scenario),
        )
        now = specs.format_datetime(specs.now_utc())
        if existing is not None:
            store.execute(
                "UPDATE climate_exposures SET exposure_level = ?, assessed_on = ?,"
                " note = ?, updated_at = ? WHERE code = ?",
                (level, day, specs.optional_text(note, "note"), now, existing["code"]),
            )
            store.audit(
                actor,
                "update",
                "climate_exposure",
                str(existing["code"]),
                f"{checked_hazard}/{checked_scenario} level={level}",
            )
            return _exposure_payload(
                store.fetch_code("climate_exposures", "climate exposure", str(existing["code"]))
            )
        if store.exists("climate_exposures", code):
            raise conflict(f"climate exposure {code!r} already exists for another scope")
        store.insert_row(
            "climate_exposures",
            {
                "code": code,
                "plant_code": plant["code"],
                "asset_code": asset,
                "hazard": checked_hazard,
                "scenario": checked_scenario,
                "exposure_level": level,
                "assessed_on": day,
                "note": specs.optional_text(note, "note"),
                "created_at": now,
                "updated_at": now,
            },
        )
        store.audit(
            actor,
            "create",
            "climate_exposure",
            code,
            f"{checked_hazard}/{checked_scenario} level={level}",
        )
    return _exposure_payload(store.fetch_code("climate_exposures", "climate exposure", code))


def list_exposures(
    store: Store,
    plant_code: str | None = None,
    hazard: str | None = None,
    scenario: str | None = None,
    min_level: int | None = None,
) -> list[Row]:
    """Exposures worst-first across plants, hazards and scenarios."""
    plant = specs.optional_code(plant_code, "plant")
    checked_hazard = specs.optional_choice(hazard, HAZARDS, "hazard")
    checked_scenario = specs.optional_choice(scenario, SCENARIOS, "scenario")
    floor = (
        specs.require_int_between(min_level, "min_level", 1, 5) if min_level is not None else None
    )
    rows = store.query_all(
        "SELECT e.*, p.name AS plant_name, ast.name AS asset_name"
        " FROM climate_exposures e JOIN plants p ON p.code = e.plant_code"
        " LEFT JOIN assets ast ON ast.code = e.asset_code"
        " WHERE (? IS NULL OR e.plant_code = ?) AND (? IS NULL OR e.hazard = ?)"
        " AND (? IS NULL OR e.scenario = ?) AND (? IS NULL OR e.exposure_level >= ?)"
        " ORDER BY e.exposure_level DESC, e.plant_code, e.hazard, e.scenario, e.code",
        (
            plant,
            plant,
            checked_hazard,
            checked_hazard,
            checked_scenario,
            checked_scenario,
            floor,
            floor,
        ),
    )
    return [_exposure_payload(row) for row in rows]


OPTION_REGISTRY = entities.Registry("adaptation_options", "adaptation option", "adaptation_option")

_OPTION_SELECT = (
    "SELECT o.*, a.risk_score AS assessment_score, a.risk_band AS assessment_band,"
    " a.asset_code AS asset_code FROM adaptation_options o"
    " JOIN resilience_assessments a ON a.code = o.assessment_code"
)


def _option_payload(row: Row) -> Row:
    score = int(row["assessment_score"])
    reduction = float(row["risk_reduction_pct"])
    residual = residual_score(score, reduction)
    points = Decimal(score) * Decimal(str(reduction)) / Decimal(100)
    per_point = (
        int(
            (Decimal(int(row["cost_cents"])) / points).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
        )
        if points > 0
        else None
    )
    return {
        **row,
        "cost": specs.format_money(int(row["cost_cents"])),
        "residual_score": residual,
        "residual_band": risk_band(int(residual))
        if residual == int(residual)
        else risk_band(int(residual) + 1),
        "risk_points_reduced": float(points),
        "cost_cents_per_point": per_point,
    }


def create_option(
    store: Store,
    actor: str | None,
    code: str,
    assessment_code: str,
    name: str,
    kind: str,
    cost: str,
    risk_reduction_pct: float,
) -> Row:
    """Propose one adaptation option against a current assessment."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    checked_kind = specs.require_choice(kind, OPTION_KINDS, "kind")
    reduction = specs.require_non_negative(risk_reduction_pct, "risk_reduction_pct")
    if reduction > 100:
        raise invalid("risk_reduction_pct", "must not exceed 100")
    cost_cents = specs.parse_money_cents(cost, "cost")

    with store.transaction():
        assessment = get_assessment(store, assessment_code)
        if assessment["status"] != "current":
            raise conflict("options attach to the current assessment, not a superseded one")
        return entities.create_entity(
            store,
            actor,
            OPTION_REGISTRY,
            code,
            {
                "plant_code": assessment["plant_code"],
                "assessment_code": assessment["code"],
                "name": specs.require_text(name, "name"),
                "kind": checked_kind,
                "cost_cents": cost_cents,
                "risk_reduction_pct": reduction,
                "status": "proposed",
                "implemented_on": None,
            },
            get_option,
            audit_detail=f"assessment={assessment['code']}",
        )


def get_option(store: Store, code: str) -> Row:
    row = store.query_one(_OPTION_SELECT + " WHERE o.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("adaptation option", specs.require_code(code))
    return _option_payload(row)


def list_options(
    store: Store,
    plant_code: str | None = None,
    assessment_code: str | None = None,
    status: str | None = None,
    kind: str | None = None,
) -> list[Row]:
    """Options cheapest per risk point first, unpriced reductions last."""
    plant = specs.optional_code(plant_code, "plant")
    assessment = specs.optional_code(assessment_code, "assessment")
    checked_status = specs.optional_choice(status, OPTION_STATUSES, "status")
    checked_kind = specs.optional_choice(kind, OPTION_KINDS, "kind")
    rows = store.query_all(
        _OPTION_SELECT + " WHERE (? IS NULL OR o.plant_code = ?)"
        " AND (? IS NULL OR o.assessment_code = ?)"
        " AND (? IS NULL OR o.status = ?) AND (? IS NULL OR o.kind = ?)"
        " ORDER BY o.plant_code, o.code",
        (
            plant,
            plant,
            assessment,
            assessment,
            checked_status,
            checked_status,
            checked_kind,
            checked_kind,
        ),
    )
    payloads = [_option_payload(row) for row in rows]
    return sorted(
        payloads,
        key=lambda item: (
            item["cost_cents_per_point"] is None,
            item["cost_cents_per_point"] or 0,
            str(item["code"]),
        ),
    )


def set_option_status(
    store: Store, actor: str | None, code: str, status: str, *, implemented_on: str | None = None
) -> Row:
    """Move an option through approval; implementation states its date."""
    actor = require_actor(actor)
    target = specs.require_choice(status, OPTION_STATUSES, "status")
    day = specs.parse_date(implemented_on, "implemented_on").isoformat() if implemented_on else None
    if target == "implemented" and day is None:
        raise invalid("implemented_on", "implementing an option requires its date")
    if target != "implemented" and day is not None:
        raise invalid("implemented_on", "only an implemented option carries a date")
    with store.transaction():
        option = store.fetch_code("adaptation_options", "adaptation option", code)
        specs.require_transition(
            "adaptation option", OPTION_TRANSITIONS, str(option["status"]), target
        )
        store.execute(
            "UPDATE adaptation_options SET status = ?, implemented_on = ? WHERE code = ?",
            (target, day, option["code"]),
        )
        store.audit(actor, "status", "adaptation_option", str(option["code"]), target)
    return get_option(store, str(option["code"]))
