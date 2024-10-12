"""Effluent reuse quality tiers and supply schemes.

Recycled-water volume accounting stays in ``recycled``; this
module owns the quality contract: a tier states per-parameter
limits for one use, and a scheme supplies one customer against
one tier. Quality rank 1 is the highest quality for a use.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, specs
from settlepoint.errors import conflict, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
USE_KINDS = ("irrigation", "industrial", "groundwater_recharge", "amenity")
TIER_STATUSES = ("active", "suspended", "retired")
SCHEME_STATUSES = ("active", "on_hold", "suspended", "closed")
COMPARATORS = ("max", "min")
TIER_TRANSITIONS = {
    "active": ("suspended", "retired"),
    "suspended": ("active", "retired"),
    "retired": (),
}
SCHEME_TRANSITIONS = {
    "active": ("on_hold", "suspended", "closed"),
    "on_hold": ("active", "suspended", "closed"),
    "suspended": ("active", "closed"),
    "closed": (),
}
TIER_REGISTRY = entities.Registry("reuse_tiers", "reuse tier", "reuse_tier")
SCHEME_REGISTRY = entities.Registry("reuse_schemes", "reuse scheme", "reuse_scheme")


def create_tier(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    tier_name: str,
    tier_use_kind: str,
    tier_quality_rank: int,
) -> Row:
    """Register one quality tier; rank is unique per plant and use."""
    use_kind = specs.require_choice(tier_use_kind, USE_KINDS, "use_kind")
    rank = specs.require_positive_int(tier_quality_rank, "quality_rank")

    def rank_free(plant: Row) -> None:
        clash = store.query_one(
            "SELECT code FROM reuse_tiers WHERE plant_code = ? AND use_kind = ?"
            " AND quality_rank = ?",
            (plant["code"], use_kind, rank),
        )
        if clash is not None:
            raise conflict(f"quality rank {rank} is already held by tier {clash['code']}")

    return entities.create_plant_entity(
        store,
        require_actor(actor),
        TIER_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(tier_name, "name"),
            "use_kind": use_kind,
            "quality_rank": rank,
            "status": "active",
        },
        get_tier,
        check=rank_free,
    )


def _limit_payload(parameter: str, comparator: str, limit_value: float) -> Row:
    return {
        "parameter": parameter,
        "comparator": comparator,
        "limit_value": limit_value,
        "unit": specs.PARAMETER_UNITS[parameter][0],
    }


def tier_limits(store: Store, tier_code: str) -> list[Row]:
    """Parameter limits of one tier, units from the parameter spec."""
    rows = store.query_all(
        "SELECT parameter, comparator, limit_value FROM reuse_tier_limits"
        " WHERE tier_code = ? ORDER BY parameter",
        (tier_code,),
    )
    return [
        _limit_payload(str(row["parameter"]), str(row["comparator"]), float(row["limit_value"]))
        for row in rows
    ]


def get_tier(store: Store, code: str) -> Row:
    tier = store.fetch_code("reuse_tiers", "reuse tier", code)
    schemes = store.query_one_required(
        "SELECT COUNT(*) AS schemes,"
        " COALESCE(SUM(status = 'active'), 0) AS active_schemes"
        " FROM reuse_schemes WHERE tier_code = ?",
        (tier["code"],),
    )
    return {
        **tier,
        "limits": tier_limits(store, str(tier["code"])),
        "schemes": int(schemes["schemes"]),
        "active_schemes": int(schemes["active_schemes"]),
    }


def set_tier_limit(
    store: Store,
    actor: str | None,
    tier_code: str,
    limit_parameter: str,
    limit_value: float,
    *,
    limit_comparator: str = "max",
) -> Row:
    """Set or replace one parameter limit on a tier, audited."""
    actor = require_actor(actor)
    parameter = specs.require_choice(limit_parameter, specs.PARAMETERS, "parameter")
    comparator = specs.require_choice(limit_comparator, COMPARATORS, "comparator")
    value = specs.require_non_negative(limit_value, "limit_value")
    if parameter == "ph" and value > 14.0:
        raise invalid("limit_value", "a pH limit must be between 0 and 14")
    with store.transaction():
        tier = store.fetch_code("reuse_tiers", "reuse tier", tier_code)
        if tier["status"] == "retired":
            raise conflict("a retired tier cannot take new limits")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO reuse_tier_limits (tier_code, parameter, comparator,"
            " limit_value, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (tier_code, parameter) DO UPDATE SET"
            " comparator = excluded.comparator, limit_value = excluded.limit_value,"
            " updated_at = excluded.updated_at",
            (tier["code"], parameter, comparator, value, now, now),
        )
        store.audit(actor, "limit", "reuse_tier", str(tier["code"]), parameter)
    return get_tier(store, str(tier["code"]))


set_tier_status = entities.status_setter(TIER_REGISTRY, TIER_TRANSITIONS, TIER_STATUSES, get_tier)


def list_tiers(
    store: Store,
    plant_code: str | None = None,
    use_kind: str | None = None,
    status: str | None = None,
) -> list[Row]:
    """Tiers with their limits, one joined query grouped in memory."""
    plant = specs.optional_code(plant_code, "plant")
    checked_use = specs.optional_choice(use_kind, USE_KINDS, "use_kind")
    checked_status = specs.optional_choice(status, TIER_STATUSES, "status")
    rows = store.query_all(
        "SELECT t.*, l.parameter AS limit_parameter, l.comparator AS limit_comparator,"
        " l.limit_value AS limit_value FROM reuse_tiers t"
        " LEFT JOIN reuse_tier_limits l ON l.tier_code = t.code"
        " WHERE (? IS NULL OR t.plant_code = ?) AND (? IS NULL OR t.use_kind = ?)"
        " AND (? IS NULL OR t.status = ?)"
        " ORDER BY t.plant_code, t.use_kind, t.quality_rank, l.parameter",
        (plant, plant, checked_use, checked_use, checked_status, checked_status),
    )
    tiers: dict[str, Row] = {}
    for row in rows:
        tier = tiers.setdefault(
            str(row["code"]),
            {key: row[key] for key in row if not key.startswith("limit_")} | {"limits": []},
        )
        if row["limit_parameter"] is not None:
            tier["limits"].append(
                _limit_payload(
                    str(row["limit_parameter"]),
                    str(row["limit_comparator"]),
                    float(row["limit_value"]),
                )
            )
    return list(tiers.values())


def create_scheme(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    scheme_tier_code: str,
    scheme_name: str,
    scheme_customer: str,
    scheme_contracted_demand_m3d: float,
    *,
    scheme_price_per_m3: str = "0",
) -> Row:
    """Register a reuse customer supplied against one tier."""
    demand = specs.require_positive(scheme_contracted_demand_m3d, "contracted_demand_m3d")
    price_cents = specs.parse_money_cents(scheme_price_per_m3, "price_per_m3")

    def tier_checked(plant: Row) -> Row:
        tier = store.fetch_code("reuse_tiers", "reuse tier", scheme_tier_code)
        if tier["plant_code"] != plant["code"]:
            raise invalid("tier", "tier belongs to another plant")
        if tier["status"] != "active":
            raise conflict("a scheme cannot start on a non-active tier")
        return {"tier_code": tier["code"], "use_kind": tier["use_kind"]}

    return entities.create_plant_entity(
        store,
        require_actor(actor),
        SCHEME_REGISTRY,
        specs.require_code(code),
        plant_code,
        {
            "name": specs.require_text(scheme_name, "name"),
            "customer": specs.require_text(scheme_customer, "customer"),
            "contracted_demand_m3d": demand,
            "price_cents_per_m3": price_cents,
            "status": "active",
            "hold_reason": "",
        },
        get_scheme,
        audit_detail=specs.require_code(scheme_tier_code, "tier"),
        check=tier_checked,
    )


_SCHEME_SELECT = (
    "SELECT s.*, t.name AS tier_name, t.quality_rank AS tier_quality_rank,"
    " t.status AS tier_status,"
    " (SELECT a.assessed_on FROM reuse_assessments a WHERE a.scheme_code = s.code"
    " ORDER BY a.assessed_on DESC, a.code DESC LIMIT 1) AS latest_assessed_on,"
    " (SELECT a.verdict FROM reuse_assessments a WHERE a.scheme_code = s.code"
    " ORDER BY a.assessed_on DESC, a.code DESC LIMIT 1) AS latest_verdict,"
    " (SELECT a.worst_parameter FROM reuse_assessments a WHERE a.scheme_code = s.code"
    " ORDER BY a.assessed_on DESC, a.code DESC LIMIT 1) AS latest_worst_parameter,"
    " (SELECT COUNT(*) FROM reuse_incidents i WHERE i.scheme_code = s.code"
    " AND i.status <> 'closed') AS open_incidents"
    " FROM reuse_schemes s JOIN reuse_tiers t ON t.code = s.tier_code"
)


def _scheme_payload(row: Row) -> Row:
    return {
        **row,
        "price_per_m3": specs.format_money(int(row["price_cents_per_m3"])),
        "open_incidents": int(row["open_incidents"]),
    }


def get_scheme(store: Store, code: str) -> Row:
    row = store.query_one(_SCHEME_SELECT + " WHERE s.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("reuse scheme", specs.require_code(code))
    return _scheme_payload(row)


def list_schemes(
    store: Store,
    plant_code: str | None = None,
    status: str | None = None,
    use_kind: str | None = None,
) -> list[Row]:
    plant = specs.optional_code(plant_code, "plant")
    checked_status = specs.optional_choice(status, SCHEME_STATUSES, "status")
    checked_use = specs.optional_choice(use_kind, USE_KINDS, "use_kind")
    rows = store.query_all(
        _SCHEME_SELECT + " WHERE (? IS NULL OR s.plant_code = ?) AND (? IS NULL OR s.status = ?)"
        " AND (? IS NULL OR s.use_kind = ?) ORDER BY s.plant_code, s.code",
        (plant, plant, checked_status, checked_status, checked_use, checked_use),
    )
    return [_scheme_payload(row) for row in rows]


def set_scheme_status(
    store: Store, actor: str | None, code: str, status: str, *, hold_reason: str = ""
) -> Row:
    """Move a scheme through its lifecycle; a hold states its reason."""
    actor = require_actor(actor)
    target = specs.require_choice(status, SCHEME_STATUSES, "status")
    reason = specs.optional_text(hold_reason, "hold_reason")
    if target == "on_hold" and not reason:
        raise invalid("hold_reason", "placing a scheme on hold requires a reason")
    with store.transaction():
        scheme = store.fetch_code("reuse_schemes", "reuse scheme", code)
        specs.require_transition("reuse scheme", SCHEME_TRANSITIONS, str(scheme["status"]), target)
        store.execute(
            "UPDATE reuse_schemes SET status = ?, hold_reason = ? WHERE code = ?",
            (target, reason if target == "on_hold" else "", scheme["code"]),
        )
        store.audit(actor, "status", "reuse_scheme", str(scheme["code"]), target)
    return get_scheme(store, str(scheme["code"]))
