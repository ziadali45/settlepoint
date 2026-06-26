"""Method options for rehabilitation schemes.

A scheme's method is chosen from recorded options -- patch,
lining and replacement each costed with design life, bore change
and disruption -- not asserted in a free-text field. Options are
seeded from stated profiles or priced individually, one row per
method, and selecting an option reprices the scheme. Scheme
lookup and lifecycle live in ``rehab_schemes``; this module owns
the option rows.
"""

from __future__ import annotations

from typing import Any

from settlepoint import rehab_schemes, rehab_scoring, specs
from settlepoint.errors import conflict, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]


def list_options(store: Store, scheme_code: str) -> list[Row]:
    """Method options for a scheme, cheapest whole-life first."""
    scheme = store.fetch_code("rehab_schemes", "rehab scheme", scheme_code)
    rows = store.query_all(
        "SELECT * FROM rehab_method_options WHERE scheme_code = ? ORDER BY method",
        (scheme["code"],),
    )
    for row in rows:
        row["selected"] = bool(row["selected"])
        row["estimated_cost"] = specs.format_money(int(row["estimated_cost_cents"]))
        # Whole-life comparison: cost spread over design life, so a
        # cheap short-lived patch is not compared like-for-like
        # with a century of replacement.
        row["cost_per_life_year_cents"] = round(
            int(row["estimated_cost_cents"]) / int(row["design_life_years"])
        )
    rows.sort(key=lambda r: (int(r["cost_per_life_year_cents"]), str(r["method"])))
    return rows


def _insert_option(
    store: Store,
    scheme: Row,
    method: str,
    estimated_cost_cents: int,
    design_life_years: int,
    capacity_change_pct: float,
    disruption: int,
    rationale: str,
) -> None:
    store.insert_reading(
        "rehab_method_options",
        {
            "scheme_code": scheme["code"],
            "method": method,
            "estimated_cost_cents": estimated_cost_cents,
            "design_life_years": design_life_years,
            "capacity_change_pct": capacity_change_pct,
            "disruption": disruption,
            "selected": 0,
            "rationale": rationale,
            "created_at": specs.format_datetime(specs.now_utc()),
        },
    )


def seed_options(store: Store, actor: str | None, scheme_code: str) -> list[Row]:
    """Cost all three methods for a scheme from stated profiles.

    Seeding is refused once any option exists, so a refresh can
    never silently overwrite an engineer's priced options.
    """
    actor = require_actor(actor)
    with store.transaction():
        scheme = rehab_schemes.get_scheme(store, scheme_code)
        if scheme["status"] in rehab_schemes.TERMINAL_STATUSES:
            raise conflict(f"scheme {scheme['code']} is {scheme['status']}")
        if list_options(store, str(scheme["code"])):
            raise conflict(f"scheme {scheme['code']} already has method options")
        for method in rehab_scoring.METHODS:
            profile = rehab_scoring.METHOD_PROFILES[method]
            _insert_option(
                store,
                scheme,
                method,
                rehab_scoring.estimate_cost_cents(
                    method, int(scheme["diameter_mm"]), float(scheme["length_m"])
                ),
                int(profile["design_life_years"]),
                float(profile["capacity_change_pct"]),
                int(profile["disruption"]),
                "seeded from stated method profile",
            )
        store.audit(actor, "options", "rehab_scheme", str(scheme["code"]), "seeded")
    return list_options(store, str(scheme["code"]))


def add_option(
    store: Store,
    actor: str | None,
    scheme_code: str,
    method: str,
    estimated_cost: str,
    design_life_years: int,
    *,
    capacity_change_pct: float = 0.0,
    disruption: int = 3,
    rationale: str = "",
) -> list[Row]:
    """Record one priced method option; one row per method."""
    actor = require_actor(actor)
    chosen = specs.require_choice(method, rehab_scoring.METHODS, "method")
    cost_cents = specs.parse_money_cents(estimated_cost, "estimated_cost")
    life = specs.require_whole(design_life_years, "design_life_years", 1, 200)
    capacity = specs.require_finite(capacity_change_pct, "capacity_change_pct")
    if capacity < -90 or capacity > 500:
        raise invalid("capacity_change_pct", "must be between -90 and 500")
    disruption_grade = specs.require_condition_grade(disruption, "disruption")
    with store.transaction():
        scheme = rehab_schemes.get_scheme(store, scheme_code)
        if scheme["status"] in rehab_schemes.TERMINAL_STATUSES:
            raise conflict(f"scheme {scheme['code']} is {scheme['status']}")
        if any(option["method"] == chosen for option in list_options(store, str(scheme["code"]))):
            raise conflict(f"scheme {scheme['code']} already has a {chosen} option")
        _insert_option(
            store,
            scheme,
            chosen,
            cost_cents,
            life,
            capacity,
            disruption_grade,
            specs.optional_text(rationale, "rationale"),
        )
        store.audit(actor, "option", "rehab_scheme", str(scheme["code"]), chosen)
    return list_options(store, str(scheme["code"]))


def select_option(store: Store, actor: str | None, scheme_code: str, method: str) -> Row:
    """Select the method; the scheme reprices to that option.

    Selection is a proposed-stage decision: once approved, the
    method and estimate are what the budget was committed
    against, so changing either needs a new scheme.
    """
    actor = require_actor(actor)
    chosen = specs.require_choice(method, rehab_scoring.METHODS, "method")
    with store.transaction():
        scheme = rehab_schemes.get_scheme(store, scheme_code)
        if scheme["status"] != "proposed":
            raise conflict("method can only be selected while the scheme is proposed")
        options = list_options(store, str(scheme["code"]))
        selected = next((o for o in options if o["method"] == chosen), None)
        if selected is None:
            raise conflict(f"scheme {scheme['code']} has no {chosen} option to select")
        store.execute(
            "UPDATE rehab_method_options SET selected = 0 WHERE scheme_code = ?", (scheme["code"],)
        )
        store.execute(
            "UPDATE rehab_method_options SET selected = 1 WHERE scheme_code = ? AND method = ?",
            (scheme["code"], chosen),
        )
        store.execute(
            "UPDATE rehab_schemes SET method = ?, estimated_cost_cents = ?, updated_at = ?"
            " WHERE code = ?",
            (
                chosen,
                int(selected["estimated_cost_cents"]),
                specs.format_datetime(specs.now_utc()),
                scheme["code"],
            ),
        )
        store.audit(actor, "select", "rehab_scheme", str(scheme["code"]), chosen)
    return rehab_schemes.get_scheme(store, str(scheme["code"]))
