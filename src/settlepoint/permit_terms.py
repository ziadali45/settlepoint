"""Consent limit-term register: the terms a forecast is judged against.

A plain permit limit is one number. A consent term says how that
number binds: as a percentile standard (95% of results at or below
the limit), an absolute maximum no single result may pass, or a
mean over an averaging period, each with an effective window, a
rolling assessment window and the fraction of the limit at which
an early alert should fire. Terms are drafted, activated,
superseded and retired rather than edited in place, so a forecast
run always points at the exact term it was judged against.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from settlepoint import compliance, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]

LIMIT_KINDS = ("percentile", "absolute", "mean")
TERM_STATUSES = ("draft", "active", "superseded", "retired")
TERM_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("active", "retired"),
    "active": ("superseded", "retired"),
    "superseded": ("retired",),
    "retired": (),
}
# The percentile a forecast assesses for each kind. Absolute terms
# are judged at the 99th percentile as a stated proxy: a fitted
# lognormal has no finite maximum, and pretending otherwise would
# hide exactly the tail the term exists to control.
ASSESSMENT_PERCENTILES = {"absolute": 99.0, "mean": 50.0}


def assessment_percentile(term: Row) -> float:
    """Percentile of the fitted distribution compared with the limit."""
    if term["limit_kind"] == "percentile":
        return float(term["percentile"])
    return ASSESSMENT_PERCENTILES[str(term["limit_kind"])]


def _check_percentile(kind: str, percentile: float | None) -> float | None:
    if kind == "percentile":
        # The common consent form is a 95th-percentile standard;
        # an unstated percentile means that, stated in the register.
        value = specs.require_finite(95.0 if percentile is None else percentile, "percentile")
        if not 50.0 < value < 100.0:
            raise invalid("percentile", "must be between 50 and 100, exclusive")
        return value
    if percentile is not None:
        raise invalid("percentile", f"only percentile terms carry one, not {kind}")
    return None


def _check_alert_fraction(value: float) -> float:
    fraction = specs.require_finite(value, "alert_fraction")
    if not 0.5 <= fraction <= 1.0:
        raise invalid("alert_fraction", "must be between 0.5 and 1.0")
    return fraction


def _effective_window(
    effective_from: str, effective_to: str | None
) -> tuple[date, date | None]:
    start = specs.parse_date(effective_from, "effective_from")
    end = specs.parse_date(effective_to, "effective_to") if effective_to else None
    if end is not None and end < start:
        raise invalid("effective_to", "must not be before effective_from")
    return start, end


def create_term(
    store: Store,
    actor: str | None,
    code: str,
    permit_code: str,
    parameter: str,
    limit_value: float,
    unit: str,
    effective_from: str,
    limit_kind: str = "percentile",
    percentile: float | None = 95.0,
    averaging: str = "daily",
    window_days: int = 90,
    alert_fraction: float = 0.85,
    effective_to: str | None = None,
    note: str = "",
) -> Row:
    """Draft one limit term on a permit; activation is a separate step."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    parameter, unit = specs.check_parameter_unit(parameter, unit)
    kind = specs.require_choice(limit_kind, LIMIT_KINDS, "limit_kind")
    pct = _check_percentile(kind, percentile)
    limit = specs.require_positive(limit_value, "limit_value")
    if parameter == "ph" and limit > 14:
        raise invalid("limit_value", "pH limit cannot exceed 14")
    averaging = specs.require_choice(averaging, specs.AVERAGING_PERIODS, "averaging")
    window = specs.require_int_between(window_days, "window_days", 7, 730)
    fraction = _check_alert_fraction(alert_fraction)
    start, end = _effective_window(effective_from, effective_to)
    with store.transaction():
        permit = compliance.get_permit(store, permit_code)
        if store.exists("permit_limit_terms", code):
            raise duplicate("permit limit term", code)
        store.execute(
            "INSERT INTO permit_limit_terms (code, permit_code, parameter,"
            " limit_kind, percentile, limit_value, unit, averaging, window_days,"
            " alert_fraction, effective_from, effective_to, status, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
            (
                code,
                permit["code"],
                parameter,
                kind,
                pct,
                limit,
                unit,
                averaging,
                window,
                fraction,
                start.isoformat(),
                end.isoformat() if end else None,
                specs.optional_text(note, "note"),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "permit_limit_term", code, str(permit["code"]))
    return get_term(store, code)


def get_term(store: Store, code: str) -> Row:
    return store.fetch_code("permit_limit_terms", "permit limit term", code)


def list_terms(
    store: Store,
    permit_code: str | None = None,
    parameter: str | None = None,
    status: str | None = None,
    limit_kind: str | None = None,
) -> list[Row]:
    permit = specs.optional_code(permit_code, "permit")
    param = specs.optional_choice(parameter, specs.PARAMETERS, "parameter")
    state = specs.optional_choice(status, TERM_STATUSES, "status")
    kind = specs.optional_choice(limit_kind, LIMIT_KINDS, "limit_kind")
    return store.query_all(
        "SELECT t.*, p.plant_code FROM permit_limit_terms t"
        " JOIN permits p ON p.code = t.permit_code"
        " WHERE (? IS NULL OR t.permit_code = ?)"
        " AND (? IS NULL OR t.parameter = ?)"
        " AND (? IS NULL OR t.status = ?)"
        " AND (? IS NULL OR t.limit_kind = ?)"
        " ORDER BY t.permit_code, t.parameter, t.effective_from, t.code",
        (permit, permit, param, param, state, state, kind, kind),
    )


def _overlapping_active(store: Store, term: Row) -> Row | None:
    """Another active term for the same determinand slot overlapping in time."""
    return store.query_one(
        "SELECT code, effective_from, effective_to FROM permit_limit_terms"
        " WHERE code != ? AND permit_code = ? AND parameter = ?"
        " AND limit_kind = ? AND averaging = ? AND status = 'active'"
        " AND effective_from <= COALESCE(?, '9999-12-31')"
        " AND COALESCE(effective_to, '9999-12-31') >= ?"
        " ORDER BY effective_from, code LIMIT 1",
        (
            term["code"],
            term["permit_code"],
            term["parameter"],
            term["limit_kind"],
            term["averaging"],
            term["effective_to"],
            term["effective_from"],
        ),
    )


def set_term_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    """Move a term through draft/active/superseded/retired.

    Activation refuses to overlap another active term for the same
    permit, determinand, kind and averaging period: two live terms
    for one slot would make every forecast ambiguous about which
    limit binds. Supersede the old term first.
    """
    actor = require_actor(actor)
    status = specs.require_choice(status, TERM_STATUSES, "status")
    with store.transaction():
        term = get_term(store, code)
        specs.require_transition(
            "permit limit term", TERM_TRANSITIONS, str(term["status"]), status
        )
        if status == "active":
            clash = _overlapping_active(store, term)
            if clash is not None:
                raise conflict(
                    f"active term {clash['code']} already covers "
                    f"{term['parameter']} ({term['limit_kind']}/{term['averaging']}) "
                    f"from {clash['effective_from']}"
                )
        store.execute(
            "UPDATE permit_limit_terms SET status = ? WHERE code = ?", (status, term["code"])
        )
        store.audit(
            actor, "status", "permit_limit_term", str(term["code"]),
            f"{term['status']}->{status}",
        )
    return get_term(store, code)


def term_in_force(term: Row, day: date) -> bool:
    """True when the term is active and its effective window covers day."""
    if term["status"] != "active":
        return False
    start = specs.parse_date(str(term["effective_from"]), "effective_from")
    if day < start:
        return False
    if term["effective_to"] is None:
        return True
    return day <= specs.parse_date(str(term["effective_to"]), "effective_to")


def effective_terms(
    store: Store, as_of: str | None = None, plant_code: str | None = None
) -> list[Row]:
    """Active terms in force on a day, optionally for one plant."""
    day = specs.as_of_day(as_of)
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT t.*, p.plant_code, p.status AS permit_status"
        " FROM permit_limit_terms t JOIN permits p ON p.code = t.permit_code"
        " WHERE t.status = 'active' AND t.effective_from <= ?"
        " AND (t.effective_to IS NULL OR t.effective_to >= ?)"
        " AND (? IS NULL OR p.plant_code = ?)"
        " ORDER BY p.plant_code, t.permit_code, t.parameter, t.code",
        (day.isoformat(), day.isoformat(), plant, plant),
    )
    return rows


def register_summary(
    store: Store, plant_code: str | None = None, as_of: str | None = None
) -> Row:
    """Register depth: terms by kind/status and what is in force now."""
    day = specs.as_of_day(as_of)
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        "SELECT t.limit_kind, t.status, t.parameter, t.effective_from,"
        " t.effective_to FROM permit_limit_terms t"
        " JOIN permits p ON p.code = t.permit_code"
        " WHERE (? IS NULL OR p.plant_code = ?)",
        (plant, plant),
    )
    by_kind = dict.fromkeys(LIMIT_KINDS, 0)
    by_status = dict.fromkeys(TERM_STATUSES, 0)
    determinands: set[str] = set()
    in_force = 0
    for row in rows:
        by_kind[str(row["limit_kind"])] += 1
        by_status[str(row["status"])] += 1
        determinands.add(str(row["parameter"]))
        if term_in_force(row, day):
            in_force += 1
    return {
        "as_of": day.isoformat(),
        "plant_code": plant,
        "terms": len(rows),
        "in_force": in_force,
        "determinands": sorted(determinands),
        "by_kind": by_kind,
        "by_status": by_status,
        "partial": not rows,
    }
