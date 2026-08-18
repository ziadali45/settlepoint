"""Odour mitigations: covers, scrubbers and before/after compare.

A mitigation attaches to one emission source in
``odour_dispersion`` with a removal efficiency; comparing it
against a dispersion run scales that run's predictions by the
remaining fraction and recomputes the odour-hour estimate, so
options can be ranked before money is spent.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, odour_dispersion, odour_scenarios, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
MITIGATION_KINDS = ("cover", "scrubber", "biofilter", "chemical_dosing", "enclosure")
MITIGATION_STATUSES = ("planned", "active", "retired")
MITIGATION_TRANSITIONS = {"planned": ("active", "retired"), "active": ("retired",), "retired": ()}
MITIGATION_REGISTRY = entities.Registry("odour_mitigations", "odour mitigation", "odour_mitigation")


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
    efficiency = specs.require_non_negative(mitigation_efficiency_pct, "efficiency_pct")
    if efficiency > 100.0:
        raise invalid("efficiency_pct", "must be at most 100")
    return entities.create_child_entity(
        store,
        require_actor(actor),
        MITIGATION_REGISTRY,
        specs.require_code(code),
        odour_dispersion.get_source,
        source_code,
        "source_code",
        {
            "kind": specs.require_choice(mitigation_kind, MITIGATION_KINDS, "kind"),
            "efficiency_pct": efficiency,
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
    run = odour_scenarios.get_run(store, run_code)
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
        "odour_hours_after_pct": odour_dispersion.odour_hours_pct(
            after, threshold, float(run["frequency_pct"])
        ),
    }
