"""Hourly CHP dispatch planning against biogas, prices and heat demand.

The planner is a stated greedy, not a solver: hours are taken in
electricity-price order (peak window first), units inside an hour
in full-load efficiency merit order, and gas is spent until it
runs out or the next start would fall below minimum load. Run
blocks shorter than a unit's minimum run are extended into the
better-priced neighbouring hour when gas remains, otherwise
dropped; a block whose gross value does not cover its start
cost is dropped too. Dropped gas is not reallocated, so the plan
is explainable hour by hour rather than optimal in hindsight.
Site electricity and heat demand are flat across the day; the
peak window reprices imports only, exports stay at the flat rate.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any, NamedTuple

from settlepoint import chp, dispatch
from settlepoint.errors import invalid

HOURS = 24
VARIANCE_TOLERANCE_PCT = 10.0


class Prices(NamedTuple):
    import_mc: int
    export_mc: int
    heat_mc: int
    peak_mc: int | None
    peak_start: int | None
    peak_end: int | None

    def import_at(self, hour: int) -> int:
        if (
            self.peak_mc is not None
            and self.peak_start is not None
            and self.peak_end is not None
            and self.peak_start <= hour < self.peak_end
        ):
            return self.peak_mc
        return self.import_mc


def _price(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid(field, "must be whole milli-cents per kWh")
    if not 0 <= value <= 10_000_000:
        raise invalid(field, "must be between 0 and 10000000 milli-cents per kWh")
    return value


def _cents(millicents: float) -> int:
    rounded = (Decimal(str(millicents)) / Decimal(1000)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(rounded)


def _slot_value(
    electricity: float,
    heat: float,
    hour: int,
    prices: Prices,
    site_left: list[float],
    heat_left: list[float],
) -> float:
    onsite = min(electricity, site_left[hour])
    useful_heat = min(heat, heat_left[hour])
    return (
        onsite * prices.import_at(hour)
        + (electricity - onsite) * prices.export_mc
        + useful_heat * prices.heat_mc
    )


def _make_slot(
    unit: dict[str, Any],
    hour: int,
    load_kw: float,
    gas_m3: float,
    prices: Prices,
    site_left: list[float],
    heat_left: list[float],
) -> dict[str, Any]:
    heat = load_kw * float(unit["heat_ratio"])
    slot = {
        "unit_code": unit["code"],
        "hour": hour,
        "load_kw": round(load_kw, 2),
        "electricity_kwh": round(load_kw, 2),
        "heat_kwh": round(heat, 2),
        "gas_m3": round(gas_m3, 3),
        "value_mc": _slot_value(load_kw, heat, hour, prices, site_left, heat_left),
    }
    site_left[hour] = max(site_left[hour] - load_kw, 0.0)
    heat_left[hour] = max(heat_left[hour] - heat, 0.0)
    return slot


def _allocate(
    units: list[dict[str, Any]],
    gas_m3: float,
    methane_pct: float,
    heat_demand_kwh: float,
    site_demand_kwh: float,
    prices: Prices,
) -> tuple[list[dict[str, Any]], float]:
    """Spend the gas hour by hour; returns slots and unspent gas."""
    energy_per_m3 = methane_pct / 100.0 * chp.METHANE_KWH_PER_M3
    site_left = [site_demand_kwh / HOURS] * HOURS
    heat_left = [heat_demand_kwh / HOURS] * HOURS
    slots: list[dict[str, Any]] = []
    gas_left = gas_m3
    if energy_per_m3 <= 0:
        return slots, gas_left
    merit = sorted(
        units, key=lambda unit: (-float(unit["full_load_efficiency_pct"]), str(unit["code"]))
    )
    for hour in sorted(range(HOURS), key=lambda h: (-prices.import_at(h), h)):
        for unit in merit:
            capacity = float(unit["capacity_kw"])
            fuel_left = gas_left * energy_per_m3
            load = min(capacity, fuel_left * float(unit["full_load_efficiency_pct"]) / 100.0)
            if load * 100.0 / capacity < float(unit["min_load_pct"]):
                continue
            efficiency = dispatch.efficiency_at(unit["curve"], load * 100.0 / capacity)
            load = min(capacity, fuel_left * efficiency / 100.0)
            if load * 100.0 / capacity < float(unit["min_load_pct"]):
                continue
            gas_needed = load / (efficiency / 100.0) / energy_per_m3
            heat = load * float(unit["heat_ratio"])
            if _slot_value(load, heat, hour, prices, site_left, heat_left) <= 0:
                continue
            slots.append(_make_slot(unit, hour, load, gas_needed, prices, site_left, heat_left))
            gas_left -= gas_needed
    return _enforce_run_rules(merit, slots, gas_left, energy_per_m3, prices, site_left, heat_left)


def _blocks(slots: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    blocks: list[list[dict[str, Any]]] = []
    for slot in sorted(slots, key=lambda item: int(item["hour"])):
        if blocks and int(slot["hour"]) == int(blocks[-1][-1]["hour"]) + 1:
            blocks[-1].append(slot)
        else:
            blocks.append([slot])
    return blocks


def _enforce_run_rules(
    units: list[dict[str, Any]],
    slots: list[dict[str, Any]],
    gas_left: float,
    energy_per_m3: float,
    prices: Prices,
    site_left: list[float],
    heat_left: list[float],
) -> tuple[list[dict[str, Any]], float]:
    """Extend or drop short blocks, then drop starts that do not pay."""
    for unit in units:
        minimum = int(unit["min_run_hours"])
        while True:
            own = [slot for slot in slots if slot["unit_code"] == unit["code"]]
            short = next((b for b in _blocks(own) if len(b) < minimum), None)
            if short is None:
                break
            occupied = {int(slot["hour"]) for slot in own}
            neighbours = [
                hour
                for hour in (int(short[0]["hour"]) - 1, int(short[-1]["hour"]) + 1)
                if 0 <= hour < HOURS and hour not in occupied
            ]
            neighbours.sort(key=lambda hour: (-prices.import_at(hour), hour))
            min_kw = float(unit["min_load_kw"])
            efficiency = dispatch.efficiency_at(unit["curve"], float(unit["min_load_pct"]))
            extension_gas = min_kw / (efficiency / 100.0) / energy_per_m3
            if neighbours and gas_left >= extension_gas:
                slots.append(
                    _make_slot(
                        unit, neighbours[0], min_kw, extension_gas, prices, site_left, heat_left
                    )
                )
                gas_left -= extension_gas
            else:
                gas_left += sum(float(slot["gas_m3"]) for slot in short)
                slots = [slot for slot in slots if slot not in short]
        start_cost_mc = int(unit["start_cost_cents"]) * 1000
        if start_cost_mc:
            own = [slot for slot in slots if slot["unit_code"] == unit["code"]]
            for block in _blocks(own):
                if sum(float(slot["value_mc"]) for slot in block) <= start_cost_mc:
                    gas_left += sum(float(slot["gas_m3"]) for slot in block)
                    slots = [slot for slot in slots if slot not in block]
    slots.sort(key=lambda slot: (int(slot["hour"]), str(slot["unit_code"])))
    return slots, gas_left
