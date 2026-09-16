"""Dated tariff periods and net energy balance per plant.

Meters, readings and the consumption summary live in ``energy``;
this module prices readings: a tariff period overrides a meter's
base tariff for its date window, and the net balance sets grid
import against on-site generation. Tariffs are milli-cents per
unit, as in ``energy``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor


def _meter_code(store: Store, meter_code: str) -> str:
    """Canonical meter code, refusing an unknown meter."""
    return str(store.fetch_code("energy_meters", "energy meter", meter_code)["code"])


def create_tariff_period(
    store: Store,
    actor: str | None,
    code: str,
    meter_code: str,
    starts_on: str,
    tariff_millicents_per_unit: int,
    ends_on: str | None = None,
) -> dict[str, Any]:
    """A dated tariff overriding the meter's base tariff.

    Periods for one meter must not overlap: a reading date must price
    at exactly one tariff, never an ambiguous pair.
    """
    actor = require_actor(actor)
    code = specs.require_code(code)
    starts = specs.parse_date(starts_on, "starts_on")
    ends = specs.parse_date(ends_on, "ends_on") if ends_on else None
    if ends is not None and ends < starts:
        raise invalid("ends_on", "must not precede starts_on")
    tariff_millicents_per_unit = specs.require_whole(
        tariff_millicents_per_unit, "tariff", 0, 10**12, " milli-cents"
    )
    with store.transaction():
        meter = _meter_code(store, meter_code)
        overlap = store.query_one(
            "SELECT code FROM energy_tariff_periods WHERE meter_code = ?"
            " AND starts_on <= COALESCE(?, '9999-12-31')"
            " AND COALESCE(ends_on, '9999-12-31') >= ?",
            (meter, ends.isoformat() if ends else None, starts.isoformat()),
        )
        if overlap is not None:
            raise conflict(f"tariff period overlaps {overlap['code']}")
        if store.exists("energy_tariff_periods", code):
            raise duplicate("tariff period", code)
        store.execute(
            "INSERT INTO energy_tariff_periods (code, meter_code, starts_on, ends_on,"
            " tariff_millicents_per_unit, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                code,
                meter,
                starts.isoformat(),
                ends.isoformat() if ends else None,
                tariff_millicents_per_unit,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "tariff_period", "energy_meter", meter, code)
    return get_tariff_period(store, code)


def get_tariff_period(store: Store, code: str) -> dict[str, Any]:
    period = store.fetch_code("energy_tariff_periods", "tariff period", code)
    period["tariff_usd_per_unit"] = round(int(period["tariff_millicents_per_unit"]) / 100_000, 5)
    return period


def list_tariff_periods(store: Store, meter_code: str) -> list[dict[str, Any]]:
    meter = _meter_code(store, meter_code)
    rows = store.query_all(
        "SELECT * FROM energy_tariff_periods WHERE meter_code = ? ORDER BY starts_on, code",
        (meter,),
    )
    for row in rows:
        row["tariff_usd_per_unit"] = round(int(row["tariff_millicents_per_unit"]) / 100_000, 5)
    return rows


def effective_tariff(store: Store, meter: dict[str, Any], on_date: str) -> int:
    """Milli-cents per unit pricing a reading on one date."""
    day = specs.parse_date(on_date, "on_date")
    row = store.query_one(
        "SELECT tariff_millicents_per_unit FROM energy_tariff_periods"
        " WHERE meter_code = ? AND starts_on <= ?"
        "   AND (ends_on IS NULL OR ends_on >= ?)"
        " ORDER BY starts_on DESC LIMIT 1",
        (meter["code"], day.isoformat(), day.isoformat()),
    )
    if row is not None:
        return int(row["tariff_millicents_per_unit"])
    return int(meter["tariff_millicents_per_unit"])


GENERATION_KINDS = ("solar", "biogas")


def net_energy_balance(store: Store, plant_code: str, since: str, until: str) -> dict[str, Any]:
    """Grid import versus on-site generation over a period.

    Electricity meters measure import; solar and biogas meters measure
    generation in kWh/m3. Self-sufficiency is generation kWh over
    import-plus-generation, reported only when both sides recorded.
    """
    plant = get_plant(store, plant_code)
    since_day = specs.parse_date(since, "since")
    until_day = specs.parse_date(until, "until")
    if until_day < since_day:
        raise invalid("until", "must not precede since")
    rows = store.query_all(
        "SELECT m.kind, m.unit, COUNT(r.reading_date) AS readings,"
        " COALESCE(SUM(r.consumption), 0) AS consumption,"
        " COALESCE(SUM(r.cost_cents), 0) AS cost_cents"
        " FROM energy_meters m LEFT JOIN energy_readings r"
        "   ON r.meter_code = m.code AND r.reading_date BETWEEN ? AND ?"
        " WHERE m.plant_code = ? GROUP BY m.kind, m.unit ORDER BY m.kind",
        (since_day.isoformat(), until_day.isoformat(), plant["code"]),
    )
    imported = next((row for row in rows if row["kind"] == "electricity"), None)
    import_kwh = float(imported["consumption"]) if imported else 0.0
    generation = [row for row in rows if row["kind"] in GENERATION_KINDS]
    solar_kwh = sum(float(row["consumption"]) for row in generation if row["unit"] == "kWh")
    total_demand = import_kwh + solar_kwh
    return {
        "plant_code": plant["code"],
        "since": since_day.isoformat(),
        "until": until_day.isoformat(),
        "import_kwh": import_kwh,
        "import_cost_cents": int(imported["cost_cents"]) if imported else 0,
        "generation_by_kind": generation,
        "solar_generation_kwh": solar_kwh,
        "net_import_kwh": round(import_kwh - solar_kwh, 3),
        "self_sufficiency_pct": (
            round(100.0 * solar_kwh / total_demand, 2) if total_demand > 0 else None
        ),
        "exporter": solar_kwh > import_kwh,
    }
