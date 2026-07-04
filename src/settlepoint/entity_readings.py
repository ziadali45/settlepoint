"""Shared daily-reading recording for code-keyed registry entities.

Asset modules (clarifiers, filters, thickeners and their
successors) record one reading per asset per day through the same
guard sequence: the asset must exist and not be in the refused
status, a second reading for the day is refused, and the insert
and its audit row share one transaction. Field validation and the
verdict rules stay with each module; this module owns the guard
sequence, the per-module :class:`ReadingShape` binding, and the
verdict-field pairing every daily verdict reports.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate

if TYPE_CHECKING:
    from settlepoint.entities import Registry, Row
    from settlepoint.store import Store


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
