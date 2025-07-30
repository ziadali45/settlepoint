"""Versioned emission-factor registry.

``carbon`` reports intensity with stated planning-default factors;
this module is where an operator pins the factors actually in force:
one row per energy kind (or per chemical, for embodied emissions)
with an effective window and a source note. A new factor supersedes
the old one explicitly, closing its window the day before, so a
figure computed for a past month can always name the factor version
it used. Where no registry factor covers a date, energy kinds fall
back to the ``carbon`` defaults and say so; chemicals have no honest
default, so their emissions are reported missing, never invented.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from settlepoint import carbon, specs
from settlepoint.chemicals import get_chemical
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
SOURCE_KINDS = (*specs.ENERGY_KINDS, "chemical")
FACTOR_STATUSES = ("active", "superseded", "retired")
# A factor still in force this long after its effective date is
# flagged stale on the watchlist: grid and fuel factors move yearly.
STALE_AFTER_DAYS = 730


def _key(source_kind: str, chemical_code: str | None) -> tuple[str, str | None]:
    kind = specs.require_choice(source_kind, SOURCE_KINDS, "source_kind")
    if kind == "chemical":
        if not chemical_code:
            raise invalid("chemical", "required for a chemical factor")
        return kind, specs.require_code(chemical_code, "chemical")
    if chemical_code:
        raise invalid("chemical", "only chemical factors name a chemical")
    return kind, None


def create_factor(
    store: Store,
    actor: str | None,
    code: str,
    factor_source_kind: str,
    factor_kg_per_unit: float,
    factor_effective_from: str,
    *,
    factor_chemical: str | None = None,
    factor_effective_until: str | None = None,
    factor_supersedes: str | None = None,
    factor_source_note: str = "",
) -> Row:
    """Register one factor version, superseding its predecessor if named."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    kind, chemical = _key(factor_source_kind, factor_chemical)
    value = specs.require_non_negative(factor_kg_per_unit, "factor_kg_per_unit")
    starts = specs.parse_date(factor_effective_from, "effective_from")
    ends = (
        specs.parse_date(factor_effective_until, "effective_until")
        if factor_effective_until
        else None
    )
    if ends is not None and ends < starts:
        raise invalid("effective_until", "must not precede effective_from")
    note = specs.optional_text(factor_source_note, "source_note")
    with store.transaction():
        if store.exists("emission_factors", code):
            raise duplicate("emission factor", code)
        unit = _unit_for(store, kind, chemical)
        superseded = _close_predecessor(store, factor_supersedes, kind, chemical, starts)
        _refuse_overlap(store, kind, chemical, starts, ends, superseded)
        store.insert_row(
            "emission_factors",
            {
                "code": code,
                "source_kind": kind,
                "chemical_code": chemical,
                "factor_kg_per_unit": value,
                "unit": unit,
                "effective_from": starts.isoformat(),
                "effective_until": ends.isoformat() if ends else None,
                "status": "active",
                "supersedes_code": superseded,
                "source_note": note,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "factor_add", "emission_factor", code, f"{kind} from {starts}")
    return get_factor(store, code)


def _unit_for(store: Store, kind: str, chemical: str | None) -> str:
    if kind != "chemical":
        return specs.ENERGY_KIND_UNITS[kind]
    if chemical is None:  # pragma: no cover - _key guarantees the pairing
        raise invalid("chemical", "required for a chemical factor")
    return str(get_chemical(store, chemical)["unit"])


def _close_predecessor(
    store: Store, supersedes: str | None, kind: str, chemical: str | None, starts: date
) -> str | None:
    if not supersedes:
        return None
    old = get_factor(store, supersedes)
    if old["source_kind"] != kind or old["chemical_code"] != chemical:
        raise invalid("supersedes", "must name a factor for the same source")
    if old["status"] != "active":
        raise conflict(f"factor {old['code']} is {old['status']}, not active")
    if starts.isoformat() <= str(old["effective_from"]):
        raise invalid("effective_from", "must follow the superseded factor's start")
    closed = (starts - timedelta(days=1)).isoformat()
    store.execute(
        "UPDATE emission_factors SET status = 'superseded', effective_until = ? WHERE code = ?",
        (closed, old["code"]),
    )
    return str(old["code"])


def _refuse_overlap(
    store: Store,
    kind: str,
    chemical: str | None,
    starts: date,
    ends: date | None,
    superseded: str | None,
) -> None:
    clash = store.query_one(
        "SELECT code FROM emission_factors WHERE source_kind = ?"
        " AND chemical_code IS ? AND status = 'active' AND code IS NOT ?"
        " AND effective_from <= COALESCE(?, '9999-12-31')"
        " AND COALESCE(effective_until, '9999-12-31') >= ? ORDER BY code LIMIT 1",
        (kind, chemical, superseded, ends.isoformat() if ends else None, starts.isoformat()),
    )
    if clash is not None:
        raise conflict(
            f"factor {clash['code']} already covers {kind} then; supersede it explicitly"
        )


def get_factor(store: Store, code: str) -> Row:
    return store.fetch_code("emission_factors", "emission factor", code)


def list_factors(
    store: Store,
    source_kind: str | None = None,
    status: str | None = None,
    chemical_code: str | None = None,
) -> list[Row]:
    return store.list_rows(
        "emission_factors",
        "source_kind, chemical_code, effective_from, code",
        {
            "source_kind": specs.optional_choice(source_kind, SOURCE_KINDS, "source_kind"),
            "status": specs.optional_choice(status, FACTOR_STATUSES, "status"),
            "chemical_code": specs.optional_code(chemical_code, "chemical"),
        },
    )


def retire_factor(store: Store, actor: str | None, code: str, retire_until: str) -> Row:
    """Close an active factor at a stated date without a successor."""
    actor = require_actor(actor)
    until = specs.parse_date(retire_until, "effective_until")
    with store.transaction():
        factor = get_factor(store, code)
        if factor["status"] != "active":
            raise conflict(f"factor {factor['code']} is {factor['status']}, not active")
        if until.isoformat() < str(factor["effective_from"]):
            raise invalid("effective_until", "must not precede effective_from")
        store.execute(
            "UPDATE emission_factors SET status = 'retired', effective_until = ? WHERE code = ?",
            (until.isoformat(), factor["code"]),
        )
        store.audit(actor, "factor_retire", "emission_factor", str(factor["code"]), str(until))
    return get_factor(store, str(factor["code"]))


def resolve(
    factors: list[Row], source_kind: str, chemical_code: str | None, on: date
) -> tuple[float | None, str | None, str]:
    """Factor in force on a date from a preloaded registry snapshot.

    Returns ``(kg_per_unit, factor_code, basis)`` where basis is
    ``registry``, ``default`` (energy kinds only) or ``missing``.
    """
    day = on.isoformat()
    for row in factors:
        if row["source_kind"] != source_kind or row["chemical_code"] != chemical_code:
            continue
        if str(row["effective_from"]) <= day and (
            row["effective_until"] is None or day <= str(row["effective_until"])
        ):
            return float(row["factor_kg_per_unit"]), str(row["code"]), "registry"
    if source_kind in carbon.DEFAULT_FACTORS_KG_PER_UNIT:
        return carbon.DEFAULT_FACTORS_KG_PER_UNIT[source_kind], None, "default"
    return None, None, "missing"


def load_factors(store: Store) -> list[Row]:
    """Whole registry in one query; period maths resolves in memory."""
    return store.query_all(
        "SELECT * FROM emission_factors ORDER BY source_kind, chemical_code, effective_from"
    )


def effective_factor(
    store: Store, source_kind: str, on_date: str, *, chemical_code: str | None = None
) -> Row:
    """The factor a figure dated ``on_date`` would use, basis stated."""
    kind, chemical = _key(source_kind, chemical_code)
    day = specs.parse_date(on_date, "on_date")
    value, code, basis = resolve(load_factors(store), kind, chemical, day)
    unit = _unit_for(store, kind, chemical)
    return {
        "source_kind": kind,
        "chemical_code": chemical,
        "on_date": day.isoformat(),
        "factor_kg_per_unit": value,
        "factor_code": code,
        "basis": basis,
        "unit": unit,
        "partial": basis != "registry",
    }
