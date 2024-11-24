"""Shared creation shape for code-keyed registry entities.

Most registries (clarifiers, filters, traps, tanks and their
successors) create a row the same way: validate the actor and code,
check the owning plant exists, refuse a duplicate code, insert with
a creation stamp, audit the creation, and return the module's own
dressed-up getter. That sequence lives here once so no registry can
forget the audit row or the duplicate check; each module keeps only
its field validation and its column values, and names its registry
once as a :class:`Registry` constant.

Callers pass ``require_actor(actor)`` and ``specs.require_code(code)``
as arguments ahead of the values mapping, so Python's left-to-right
argument evaluation preserves the error precedence callers had when
the sequence was written out longhand: actor first, then code, then
field validation, then the plant and duplicate checks inside the
transaction.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
GetFn = Callable[[Store, str], Row]


@dataclass(frozen=True)
class Registry:
    """One code-keyed registry: its table and how errors/audit name it.

    ``label`` is the human name in duplicate/not-found errors
    (``"grease trap"``); ``audit_entity`` is the snake-case name the
    audit trail records (``"grease_trap"``). Keeping the three
    spellings together stops them drifting apart between the
    create, list and status paths of one module.
    """

    table: str
    label: str
    audit_entity: str


def _create(
    registry: Registry,
    store: Store,
    actor: str,
    code: str,
    values: dict[str, Any],
    get_fn: GetFn,
    audit_detail: str,
) -> Row:
    actor = require_actor(actor)
    code = specs.require_code(code)
    with store.transaction():
        if store.exists(registry.table, code):
            raise duplicate(registry.label, code)
        store.insert_row(
            registry.table,
            {"code": code, **values, "created_at": specs.format_datetime(specs.now_utc())},
        )
        store.audit(actor, "create", registry.audit_entity, code, audit_detail)
    return get_fn(store, code)


def create_entity(
    store: Store,
    actor: str,
    registry: Registry,
    code: str,
    values: dict[str, Any],
    get_fn: GetFn,
    *,
    audit_detail: str = "",
) -> Row:
    """Create one code-keyed entity that belongs to no plant.

    ``values`` holds the module's already-validated columns other
    than ``code`` and ``created_at``, which are stamped here.
    """
    return _create(registry, store, actor, code, values, get_fn, audit_detail)


def create_named_entity(
    store: Store,
    actor: str,
    registry: Registry,
    code: str,
    name: str,
    values: dict[str, Any],
    get_fn: GetFn,
) -> Row:
    """Create a named entity whose audit detail is its name.

    Customers, operators and chemicals share the shape: a checked
    ``name`` column audited under the same name. Callers pass
    ``require_actor(actor)``, ``specs.require_code(code)`` and
    ``specs.require_text(name, "name")`` ahead of the extra values,
    preserving validation order; the name is checked once, not
    again for the audit detail.
    """
    return _create(registry, store, actor, code, {"name": name, **values}, get_fn, name)


def create_plant_entity(
    store: Store,
    actor: str,
    registry: Registry,
    code: str,
    plant_code: str,
    values: dict[str, Any],
    get_fn: GetFn,
    *,
    audit_detail: str | None = None,
    check: Callable[[Row], dict[str, Any] | None] | None = None,
) -> Row:
    """Create one plant-owned entity, audited against its plant.

    The plant lookup, duplicate check and insert share one
    transaction, so a plant deleted mid-create cannot leave an
    orphan row. ``values`` excludes ``code``, ``plant_code`` and
    ``created_at``. The audit detail defaults to the plant code;
    registries that historically audited another field pass it
    explicitly. ``check`` runs against the plant row inside the
    transaction and may return extra column values (for example a
    validated unit code) to merge into the insert.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        extra = check(plant) if check is not None else None
        return _create(
            registry,
            store,
            actor,
            code,
            {"plant_code": plant["code"], **values, **(extra or {})},
            get_fn,
            str(plant["code"]) if audit_detail is None else audit_detail,
        )


def set_status(
    store: Store,
    actor: str,
    registry: Registry,
    transitions: dict[str, tuple[str, ...]],
    statuses: tuple[str, ...],
    get_fn: GetFn,
    code: str,
    status: str,
    *,
    allow_same: bool = False,
    audit_transition: bool = False,
) -> Row:
    """Move one registry entity through its status lifecycle, audited.

    Transition rules stay with each module (its ``TRANSITIONS``
    table); the validate-update-audit-return sequence is shared
    so no registry can forget the audit row. The table name comes
    from the module's own :class:`Registry` constant, never input.
    ``allow_same`` covers registries where re-asserting the current
    status is a no-op; ``audit_transition`` records the audit detail
    as ``current->target`` instead of just the target.
    """
    target = specs.require_choice(status, statuses, "status")
    with store.transaction():
        entity = store.fetch_code(registry.table, registry.label, code)
        current = str(entity["status"])
        specs.require_transition(
            registry.label, transitions, current, target, allow_same=allow_same
        )
        if "updated_at" in store.table_columns(registry.table):
            store.execute(
                f"UPDATE {registry.table} SET status = ?, updated_at = ? WHERE code = ?",
                (target, specs.format_datetime(specs.now_utc()), entity["code"]),
            )
        else:
            store.execute(
                f"UPDATE {registry.table} SET status = ? WHERE code = ?", (target, entity["code"])
            )
        detail = f"{current}->{target}" if audit_transition else target
        store.audit(actor, "status", registry.audit_entity, str(entity["code"]), detail)
    return get_fn(store, str(entity["code"]))


def status_setter(
    registry: Registry,
    transitions: dict[str, tuple[str, ...]],
    statuses: tuple[str, ...],
    get_fn: GetFn,
    *,
    allow_same: bool = False,
    audit_transition: bool = False,
) -> Callable[[Store, str | None, str, str], Row]:
    """Bind one registry's lifecycle into its module-level setter.

    Modules name the result (``set_outlet_status`` and kin) so the
    public API stays explicit while the binding is written once.
    ``allow_same`` and ``audit_transition`` carry the same meaning
    as in :func:`set_status`.
    """

    def set_entity_status(store: Store, actor: str | None, code: str, status: str) -> Row:
        return set_status(
            store,
            require_actor(actor),
            registry,
            transitions,
            statuses,
            get_fn,
            code,
            status,
            allow_same=allow_same,
            audit_transition=audit_transition,
        )

    return set_entity_status


def create_child_entity(
    store: Store,
    actor: str,
    registry: Registry,
    code: str,
    parent_getter: GetFn,
    parent_code: str,
    parent_column: str,
    values: dict[str, Any],
    get_fn: GetFn,
    *,
    audit_prefix: str,
    check: Callable[[Row], None] | None = None,
) -> Row:
    """Create one entity owned by a non-plant parent (operator, permit).

    The parent lookup, the caller's extra ``check`` against the
    parent row, the duplicate refusal and the insert share one
    transaction, so the check cannot race the write it guards.
    The audit detail names the parent as ``prefix=CODE``.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    with store.transaction():
        parent = parent_getter(store, parent_code)
        if check is not None:
            check(parent)
        return _create(
            registry,
            store,
            actor,
            code,
            {parent_column: parent["code"], **values},
            get_fn,
            f"{audit_prefix}={parent['code']}",
        )


def single_per_catchment_check(
    store: Store, registry: Registry, code: str
) -> Callable[[Row], None]:
    """Refuse a second plan/profile for one catchment, or a dead one.

    Drought plans and CSO profiles are one-per-catchment; the
    table and label come from the caller's own registry constant,
    never input, and the catchment code stays a bound parameter.
    """

    def check_catchment(catchment: Row) -> None:
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")
        existing = store.query_one(
            f"SELECT code FROM {registry.table} WHERE catchment_code = ?", (catchment["code"],)
        )
        if existing is not None and existing["code"] != code:
            raise conflict(f"catchment already has {registry.label} {existing['code']}")

    return check_catchment


def list_child_entities(
    store: Store,
    registry: Registry,
    parent_column: str,
    statuses: tuple[str, ...],
    get_fn: GetFn,
    parent_code: str | None = None,
    status: str | None = None,
) -> list[Row]:
    """Child-owned registry rows filtered by parent/status, dressed.

    The parent column name is a module constant from the caller,
    never input; filter values stay bound parameters.
    """
    parent = specs.optional_code(parent_code, "parent")
    wanted = specs.optional_choice(status, statuses, "status")
    rows = store.query_all(
        f"SELECT code FROM {registry.table}"
        f" WHERE (? IS NULL OR {parent_column} = ?) AND (? IS NULL OR status = ?)"
        f" ORDER BY {parent_column}, code",
        (parent, parent, wanted, wanted),
    )
    return [get_fn(store, str(row["code"])) for row in rows]


def record_reading(
    store: Store,
    actor: str,
    registry: Registry,
    readings_table: str,
    foreign_key: str,
    code: str,
    day: str,
    values: dict[str, Any],
    verdict: Callable[[Row, Row], Row],
    *,
    reading_label: str,
    refused_status: str = "out_of_service",
    refused_message: str,
) -> Row:
    """Record one asset's daily reading, verdict merged into the result.

    Asset modules (clarifiers, filters, thickeners and their
    successors) share the guard sequence: the asset must exist and
    not be in the refused status, one reading per asset per day,
    insert and audit in one transaction. Field validation and the
    verdict rules stay with each module.
    """
    with store.transaction():
        unit = store.fetch_code(registry.table, registry.label, code)
        if unit["status"] == refused_status:
            raise conflict(refused_message)
        existing = store.query_one(
            f"SELECT 1 AS x FROM {readings_table} WHERE {foreign_key} = ? AND read_on = ?",
            (unit["code"], day),
        )
        if existing is not None:
            raise duplicate(reading_label, f"{unit['code']}/{day}")
        store.insert_reading(
            readings_table,
            {
                foreign_key: unit["code"],
                "read_on": day,
                **values,
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "record", registry.audit_entity, str(unit["code"]), day)
    row = {foreign_key: unit["code"], "read_on": day, **values}
    return {**row, **verdict(unit, row)}


@dataclass(frozen=True)
class ReadingShape:
    """One asset module's daily-reading shape, named once per module."""

    registry: Registry
    readings_table: str
    foreign_key: str
    reading_label: str
    refused_message: str


def record_shaped_reading(
    store: Store,
    actor: str,
    shape: ReadingShape,
    code: str,
    day: str,
    values: dict[str, Any],
    optional: dict[str, float | None],
    verdict: Callable[[Row, Row], Row],
) -> Row:
    """Record a reading from required plus optional measurements.

    Optional measurements are validated as non-negative (``None``
    stays unmeasured) after the caller's required values, matching
    the longhand order, then the shared guard sequence runs.
    """
    merged = {**values, **specs.optional_non_negative(optional)}
    return record_reading(
        store,
        actor,
        shape.registry,
        shape.readings_table,
        shape.foreign_key,
        code,
        day,
        merged,
        verdict,
        reading_label=shape.reading_label,
        refused_message=shape.refused_message,
    )


def verdict_fields(problems: list[str], ok_key: str = "compliant") -> dict[str, Any]:
    """The problems list plus its boolean mirror, as verdicts report it.

    Daily-reading verdicts name the positive state differently
    (``compliant``, ``performing``) but always pair it with the full
    problem list, so a reader never has to infer why a day failed.
    """
    return {"problems": problems, ok_key: not problems}
