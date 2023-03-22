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


def record_reading(
    store: Store,
    actor: str | None,
    meter_code: str,
    reading_date: str,
    consumption: float,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(reading_date, "reading_date")
    amount = specs.require_non_negative(consumption, "consumption")
    with store.transaction():
        meter = get_meter(store, meter_code)
        existing = store.query_one(
            "SELECT 1 AS x FROM energy_readings WHERE meter_code = ? AND reading_date = ?",
            (meter["code"], day.isoformat()),
        )
        if existing is not None:
            raise duplicate("energy reading", f"{meter['code']}/{day.isoformat()}")
        cost = reading_cost_cents(amount, int(meter["tariff_millicents_per_unit"]))
        store.execute(
            "INSERT INTO energy_readings (meter_code, reading_date, consumption, cost_cents)"
            " VALUES (?, ?, ?, ?)",
            (meter["code"], day.isoformat(), amount, cost),
        )
        store.audit(
            actor,
            "energy_reading",
            "energy_meter",
            str(meter["code"]),
            f"{day.isoformat()} consumption={amount} {meter['unit']}",
        )
    return {
        "meter_code": meter["code"],
        "plant_code": meter["plant_code"],
        "kind": meter["kind"],
        "unit": meter["unit"],
        "reading_date": day.isoformat(),
        "consumption": amount,
        "cost_cents": cost,
    }


def list_readings(
    store: Store,
    meter_code: str,
    since: str | None = None,
    until: str | None = None,
) -> list[dict[str, Any]]:
    meter = get_meter(store, meter_code)
    since_day = specs.parse_date(since, "since") if since else None
    until_day = specs.parse_date(until, "until") if until else None
    if since_day and until_day and until_day < since_day:
        raise invalid("until", "must not precede since")
    return store.query_all(
        "SELECT * FROM energy_readings WHERE meter_code = ?"
        " AND (? IS NULL OR reading_date >= ?) AND (? IS NULL OR reading_date <= ?)"
        " ORDER BY reading_date",
        (
            meter["code"],
            since_day.isoformat() if since_day else None,
            since_day.isoformat() if since_day else None,
            until_day.isoformat() if until_day else None,
            until_day.isoformat() if until_day else None,
        ),
    )


def energy_summary(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    """Consumption and cost by kind, plus electricity intensity.

    Intensity is kWh per cubic metre treated over the same period. If
    flow readings are missing for part of the period the intensity is
    still reported but flagged partial, never silently presented as
    complete.
    """
    plant = get_plant(store, plant_code)
    since_day = specs.parse_date(since, "since")
    until_day = specs.parse_date(until, "until")
    if until_day < since_day:
        raise invalid("until", "must not precede since")
    by_kind = store.query_all(
        "SELECT m.kind, m.unit, COUNT(r.reading_date) AS readings,"
        " COALESCE(SUM(r.consumption), 0) AS consumption,"
        " COALESCE(SUM(r.cost_cents), 0) AS cost_cents"
        " FROM energy_meters m LEFT JOIN energy_readings r"
        "   ON r.meter_code = m.code AND r.reading_date BETWEEN ? AND ?"
        " WHERE m.plant_code = ?"
        " GROUP BY m.kind, m.unit ORDER BY m.kind",
        (since_day.isoformat(), until_day.isoformat(), plant["code"]),
    )
    flow = store.query_one(
        "SELECT COUNT(*) AS days, COALESCE(SUM(flow_m3), 0) AS total_flow_m3"
        " FROM flow_readings WHERE plant_code = ? AND reading_date BETWEEN ? AND ?",
        (plant["code"], since_day.isoformat(), until_day.isoformat()),
    )
    assert flow is not None
    expected_days = (until_day - since_day).days + 1
    recorded_days = int(flow["days"])
    total_flow = float(flow["total_flow_m3"])
    electricity = next((row for row in by_kind if row["kind"] == "electricity"), None)
    kwh = float(electricity["consumption"]) if electricity else 0.0
    return {
        "plant_code": plant["code"],
        "since": since_day.isoformat(),
        "until": until_day.isoformat(),
        "by_kind": by_kind,
        "total_cost_cents": sum(int(row["cost_cents"]) for row in by_kind),
        "electricity_kwh": kwh,
        "total_flow_m3": total_flow,
        "kwh_per_m3": round(kwh / total_flow, 4) if total_flow > 0 else None,
        "expected_flow_days": expected_days,
        "recorded_flow_days": recorded_days,
        "partial": recorded_days < expected_days,
    }
