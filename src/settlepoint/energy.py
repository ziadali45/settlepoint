"""Energy metering and consumption per plant.

Each meter measures one kind of energy in its natural unit (electricity
and solar in kWh, gas in m3, diesel in litres). Tariffs are stored in
milli-cents per unit so fractional-cent prices stay exact; reading
costs round half-up to whole cents at record time.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor


def create_meter(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    tariff_millicents_per_unit: int = 0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, specs.ENERGY_KINDS, "kind")
    if isinstance(tariff_millicents_per_unit, bool) or not isinstance(
        tariff_millicents_per_unit, int
    ):
        raise invalid("tariff", "must be a whole number of milli-cents")
    if tariff_millicents_per_unit < 0:
        raise invalid("tariff", "must not be negative")
    with store.transaction():
        plant = get_plant(store, plant_code)
        if store.exists("energy_meters", code):
            raise duplicate("energy meter", code)
        store.execute(
            "INSERT INTO energy_meters"
            " (code, plant_code, name, kind, unit, tariff_millicents_per_unit, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                name,
                kind,
                specs.ENERGY_KIND_UNITS[kind],
                tariff_millicents_per_unit,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "energy_meter", code, f"plant={plant['code']} kind={kind}")
    return get_meter(store, code)


def get_meter(store: Store, code: str) -> dict[str, Any]:
    meter = store.fetch_code("energy_meters", "energy meter", code)
    meter["tariff_usd_per_unit"] = round(int(meter["tariff_millicents_per_unit"]) / 100_000, 5)
    return meter


def list_meters(
    store: Store, plant_code: str | None = None, kind: str | None = None
) -> list[dict[str, Any]]:
    if kind is not None:
        kind = specs.require_choice(kind, specs.ENERGY_KINDS, "kind")
    plant = specs.require_code(plant_code, "plant") if plant_code else None
    rows = store.query_all(
        "SELECT m.*, COUNT(r.reading_date) AS readings,"
        " COALESCE(SUM(r.consumption), 0) AS total_consumption,"
        " COALESCE(SUM(r.cost_cents), 0) AS total_cost_cents"
        " FROM energy_meters m LEFT JOIN energy_readings r ON r.meter_code = m.code"
        " WHERE (? IS NULL OR m.plant_code = ?) AND (? IS NULL OR m.kind = ?)"
        " GROUP BY m.code ORDER BY m.plant_code, m.code",
        (plant, plant, kind, kind),
    )
    for row in rows:
        row["tariff_usd_per_unit"] = round(int(row["tariff_millicents_per_unit"]) / 100_000, 5)
    return rows


def reading_cost_cents(consumption: float, tariff_millicents_per_unit: int) -> int:
    """Exact reading cost: consumption x tariff, half-up to whole cents."""
    millicents = Decimal(str(consumption)) * Decimal(tariff_millicents_per_unit)
    cents = (millicents / Decimal(1000)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(cents)
