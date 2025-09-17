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

from settlepoint import entities, network, network_assets, ranking, sediment_mgmt, specs
from settlepoint.errors import conflict, invalid, not_found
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


def add_package_item(
    store: Store, actor: str | None, package_code: str, pipe_code: str, sequence_no: int
) -> Row:
    """Add a pipe, snapshotting its latest surveyed depth as before."""
    actor = require_actor(actor)
    sequence = specs.require_positive_int(sequence_no, "sequence_no")
    with store.transaction():
        package = get_package(store, package_code)
        if package["status"] in ("complete", "cancelled"):
            raise conflict(f"package {package['code']} is {package['status']}")
        pipe = network_assets.get_pipe(store, pipe_code)
        if pipe["catchment_code"] != package["catchment_code"]:
            raise conflict("pipe belongs to a different catchment than the package")
        surveys = [
            s
            for s in sediment_mgmt.list_surveys(store, None, str(package["catchment_code"]))
            if s["pipe_code"] == pipe["code"]
        ]
        if not surveys:
            raise conflict(f"pipe {pipe['code']} has no sediment survey to verify against")
        clash = store.query_one(
            "SELECT pipe_code FROM cleansing_package_items"
            " WHERE package_code = ? AND (pipe_code = ? OR sequence_no = ?)",
            (package["code"], pipe["code"], sequence),
        )
        if clash is not None:
            raise conflict("package already has that pipe or sequence")
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO cleansing_package_items (package_code, pipe_code, sequence_no,"
            " before_depth_mm, before_survey_code, after_depth_mm, removed_kg,"
            " verified_on, created_at, updated_at) VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)",
            (
                package["code"],
                pipe["code"],
                sequence,
                surveys[-1]["depth_mm"],
                surveys[-1]["code"],
                now,
                now,
            ),
        )
        store.audit(actor, "add_item", "cleansing_package", str(package["code"]), str(pipe["code"]))
    return get_package(store, str(package["code"]))


def verify_package_item(
    store: Store,
    actor: str | None,
    package_code: str,
    pipe_code: str,
    verified_on: str,
    after_depth_mm: float,
    removed_kg: float,
) -> Row:
    """Record the after depth for one item and judge it."""
    actor = require_actor(actor)
    day = specs.parse_date(verified_on, "verified_on")
    after = specs.require_non_negative(after_depth_mm, "after_depth_mm")
    removed = specs.require_non_negative(removed_kg, "removed_kg")
    with store.transaction():
        package = get_package(store, package_code)
        if package["status"] in ("complete", "cancelled"):
            raise conflict(f"package {package['code']} is {package['status']}")
        pipe = network_assets.get_pipe(store, pipe_code)
        if after > float(pipe["diameter_mm"]):
            raise invalid("after_depth_mm", "cannot exceed the pipe diameter")
        item = store.query_one(
            "SELECT * FROM cleansing_package_items WHERE package_code = ? AND pipe_code = ?",
            (package["code"], pipe["code"]),
        )
        if item is None:
            raise not_found("cleansing package item", f"{package['code']}/{pipe['code']}")
        if item["after_depth_mm"] is not None:
            raise conflict("item is already verified; re-verification needs a new package")
        if day.isoformat() < str(package["planned_on"]):
            raise invalid("verified_on", "must not precede the planned date")
        store.execute(
            "UPDATE cleansing_package_items SET after_depth_mm = ?, removed_kg = ?,"
            " verified_on = ?, updated_at = ? WHERE package_code = ? AND pipe_code = ?",
            (
                after,
                removed,
                day.isoformat(),
                specs.format_datetime(specs.now_utc()),
                package["code"],
                pipe["code"],
            ),
        )
        store.audit(actor, "verify", "cleansing_package", str(package["code"]), str(pipe["code"]))
    return get_package(store, str(package["code"]))


def set_package_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    actor = require_actor(actor)
    target = specs.require_choice(status, PACKAGE_STATUSES, "status")
    with store.transaction():
        package = get_package(store, code)
        if target == "complete" and (
            int(package["item_count"]) == 0
            or int(package["verified_items"]) < int(package["item_count"])
        ):
            raise conflict("a package cannot complete with unverified items")
        return entities.set_status(
            store,
            actor,
            PACKAGE_REGISTRY,
            PACKAGE_TRANSITIONS,
            PACKAGE_STATUSES,
            get_package,
            code,
            target,
        )
