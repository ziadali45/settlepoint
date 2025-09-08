"""Cleansing work packages with before/after verification.

A package groups pipes in one catchment for one cleansing visit.
Adding a pipe snapshots its latest surveyed depth as the before
evidence; verification then records the after depth and removed
mass, and passes only when the residual bore share is at most
the stated 10% target and at least half the depth was removed.
A package cannot complete while any item is unverified.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, network, ranking, specs
from settlepoint.errors import conflict
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
PACKAGE_METHODS = ("jetting", "vacuum", "combination", "manual")
PACKAGE_STATUSES = ("planned", "scheduled", "in_progress", "complete", "cancelled")
PACKAGE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("scheduled", "cancelled"),
    "scheduled": ("in_progress", "cancelled"),
    "in_progress": ("complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}
RESIDUAL_TARGET_PCT = 10.0
MIN_REDUCTION_PCT = 50.0
PACKAGE_REGISTRY = entities.Registry("cleansing_packages", "cleansing package", "cleansing_package")


def _item_verdict(item: Row) -> Row:
    diameter = float(item["diameter_mm"])
    before_pct = round(100.0 * float(item["before_depth_mm"]) / diameter, 2)
    if item["after_depth_mm"] is None:
        return {
            "before_pct_of_diameter": before_pct,
            "after_pct_of_diameter": None,
            "reduction_pct": None,
            "problems": ["unverified"],
            "verified_ok": False,
        }
    after_pct = round(100.0 * float(item["after_depth_mm"]) / diameter, 2)
    reduction = ranking.pct(
        float(item["before_depth_mm"]) - float(item["after_depth_mm"]),
        float(item["before_depth_mm"]),
        2,
    )
    problems = []
    if after_pct > RESIDUAL_TARGET_PCT:
        problems.append("residual_above_target")
    if reduction is not None and reduction < MIN_REDUCTION_PCT:
        problems.append("reduction_below_minimum")
    if float(item["after_depth_mm"]) > float(item["before_depth_mm"]):
        problems.append("sediment_increased")
    return {
        "before_pct_of_diameter": before_pct,
        "after_pct_of_diameter": after_pct,
        "reduction_pct": reduction,
        **entities.verdict_fields(problems, "verified_ok"),
    }


def package_items(store: Store, package_code: str) -> list[Row]:
    rows = store.query_all(
        "SELECT i.*, p.diameter_mm, p.length_m FROM cleansing_package_items i"
        " JOIN pipe_segments p ON p.code = i.pipe_code"
        " WHERE i.package_code = ? ORDER BY i.sequence_no",
        (package_code,),
    )
    return [{**row, **_item_verdict(row)} for row in rows]


def get_package(store: Store, code: str) -> Row:
    package = store.fetch_code("cleansing_packages", "cleansing package", code)
    items = package_items(store, str(package["code"]))
    verified = [i for i in items if i["after_depth_mm"] is not None]
    return {
        **package,
        "estimated_cost": specs.format_money(int(package["estimated_cost_cents"])),
        "items": items,
        "item_count": len(items),
        "verified_items": len(verified),
        "passed_items": sum(1 for i in verified if i["verified_ok"]),
        "removed_kg": ranking.total(verified, "removed_kg"),
        "residual_target_pct": RESIDUAL_TARGET_PCT,
        "min_reduction_pct": MIN_REDUCTION_PCT,
        "partial": not items or len(verified) < len(items),
    }


def create_package(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    package_name: str,
    package_planned_on: str,
    package_method: str,
    *,
    package_estimated_cost: str = "0",
    package_crew_hours: float = 0.0,
) -> Row:
    """Open a planned cleansing package in one catchment."""
    values = {
        "name": specs.require_text(package_name, "name"),
        "planned_on": specs.parse_date(package_planned_on, "planned_on").isoformat(),
        "method": specs.require_choice(package_method, PACKAGE_METHODS, "method"),
        "estimated_cost_cents": specs.parse_money_cents(package_estimated_cost, "estimated_cost"),
        "crew_hours": specs.require_non_negative(package_crew_hours, "crew_hours"),
        "status": "planned",
    }

    def check(catchment: Row) -> None:
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        PACKAGE_REGISTRY,
        specs.require_code(code),
        network.get_catchment,
        catchment_code,
        "catchment_code",
        values,
        get_package,
        audit_prefix="catchment",
        check=check,
    )


def list_packages(
    store: Store, catchment_code: str | None = None, status: str | None = None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    wanted = specs.optional_choice(status, PACKAGE_STATUSES, "status")
    rows = store.query_all(
        "SELECT code FROM cleansing_packages"
        " WHERE (? IS NULL OR catchment_code = ?) AND (? IS NULL OR status = ?)"
        " ORDER BY catchment_code, planned_on, code",
        (catchment, catchment, wanted, wanted),
    )
    return [get_package(store, str(row["code"])) for row in rows]
