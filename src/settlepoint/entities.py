"""Shared creation shape for code-keyed registry entities.

Most registries (clarifiers, filters, traps, tanks and their
successors) create a row the same way: validate the actor and code,
check the owning plant exists, refuse a duplicate code, insert with
a creation stamp, audit the creation, and return the module's own
dressed-up getter. That sequence lives here once so no registry can
forget the audit row or the duplicate check; each module keeps only
its field validation and its column values.

Callers pass ``require_actor(actor)`` and ``specs.require_code(code)``
as arguments ahead of the values mapping, so Python's left-to-right
argument evaluation preserves the error precedence callers had when
the sequence was written out longhand: actor first, then code, then
field validation, then the plant and duplicate checks inside the
transaction.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
GetFn = Callable[[Store, str], Row]


def _create(
    store: Store,
    actor: str,
    table: str,
    label: str,
    audit_entity: str,
    code: str,
    values: dict[str, Any],
    get_fn: GetFn,
    audit_detail: str,
) -> Row:
    actor = require_actor(actor)
    code = specs.require_code(code)
    with store.transaction():
        if store.exists(table, code):
            raise duplicate(label, code)
        store.insert_row(
            table, {"code": code, **values, "created_at": specs.format_datetime(specs.now_utc())}
        )
        store.audit(actor, "create", audit_entity, code, audit_detail)
    return get_fn(store, code)


def create_entity(
    store: Store,
    actor: str,
    table: str,
    label: str,
    audit_entity: str,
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
    return _create(store, actor, table, label, audit_entity, code, values, get_fn, audit_detail)


def create_plant_entity(
    store: Store,
    actor: str,
    table: str,
    label: str,
    audit_entity: str,
    code: str,
    plant_code: str,
    values: dict[str, Any],
    get_fn: GetFn,
    *,
    audit_detail: str | None = None,
) -> Row:
    """Create one plant-owned entity, audited against its plant.

    The plant lookup, duplicate check and insert share one
    transaction, so a plant deleted mid-create cannot leave an
    orphan row. ``values`` excludes ``code``, ``plant_code`` and
    ``created_at``. The audit detail defaults to the plant code;
    registries that historically audited another field pass it
    explicitly.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        return _create(
            store,
            actor,
            table,
            label,
            audit_entity,
            code,
            {"plant_code": plant["code"], **values},
            get_fn,
            str(plant["code"]) if audit_detail is None else audit_detail,
        )


def verdict_fields(problems: list[str], ok_key: str = "compliant") -> dict[str, Any]:
    """The problems list plus its boolean mirror, as verdicts report it.

    Daily-reading verdicts name the positive state differently
    (``compliant``, ``performing``) but always pair it with the full
    problem list, so a reader never has to infer why a day failed.
    """
    return {"problems": problems, ok_key: not problems}
