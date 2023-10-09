"""Septage receiving: tanker loads tipped at the inlet works.

Septage is small in volume and large in strength, so a busy
receiving day can shock a works that looked comfortable on flow
alone. Loads are logged by haulier and source with volume,
optional BOD and charge; the summary puts the received load
against the plant's design flow, names the peak day, and prices
the service per cubic metre.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import duplicate
from settlepoint.store import Store, require_actor

# Typical septage strength when no sample was taken, stated in output.
DEFAULT_BOD_MG_L = 6000.0


def record_load(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    haulier: str,
    source_kind: str,
    received_on: str,
    volume_m3: float,
    *,
    bod_mg_l: float | None = None,
    charge: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    haulier = specs.require_text(haulier, "haulier")
    source_kind = specs.require_choice(source_kind, specs.SEPTAGE_SOURCES, "source_kind")
    day = specs.parse_date(received_on, "received_on").isoformat()
    volume = specs.require_positive(volume_m3, "volume_m3")
    bod = specs.require_non_negative(bod_mg_l, "bod_mg_l") if bod_mg_l is not None else None
    charge_cents = specs.parse_money_cents(charge, "charge") if charge is not None else 0
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("septage_loads", code):
            raise duplicate("septage load", code)
        store.execute(
            "INSERT INTO septage_loads (code, plant_code, haulier, source_kind,"
            " received_on, volume_m3, bod_mg_l, charge_cents, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                haulier,
                source_kind,
                day,
                volume,
                bod,
                charge_cents,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "receive", "septage", code, f"{volume:g} m3 from {haulier}")
    return get_load(store, code)


def get_load(store: Store, code: str) -> dict[str, Any]:
    return store.fetch_code("septage_loads", "septage load", code)


def list_loads(
    store: Store,
    plant_code: str | None = None,
    haulier: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT * FROM septage_loads WHERE (? IS NULL OR plant_code = ?)"
        " AND (? IS NULL OR haulier = ?)"
        " AND (? IS NULL OR received_on >= ?) AND (? IS NULL OR received_on <= ?)"
        " ORDER BY received_on DESC, code",
        (plant, plant, haulier, haulier, *specs.optional_date_range(since, until)),
    )
