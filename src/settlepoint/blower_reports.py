"""DO setpoint, blower staging and aeration league tables.

The setpoint comes from nitrifier kinetics, not a rule of thumb:
maximum growth follows the usual temperature correction, the
growth the sludge age must sustain is one over the SRT plus
decay, and the Monod half-saturation for oxygen inverts to the
dissolved oxygen that sustains exactly that growth. A carbon-only
floor applies when there is no nitrogen load, and a sludge age
too short for the temperature is reported unsustainable instead
of returning an ever-larger setpoint. Staging enumerates every
subset of available blowers under an affine part-load power
model (20 percent no-load draw), so the recommended combination
is the measured optimum of that stated model, not a greedy guess.
"""

from __future__ import annotations

from itertools import combinations
from typing import Any

from settlepoint import blower_opt, plants, specs
from settlepoint.errors import invalid
from settlepoint.store import Store

Row = dict[str, Any]
NITRIFIER_MU_MAX_20_PER_DAY = 0.75
NITRIFIER_THETA = 1.072
NITRIFIER_DECAY_20_PER_DAY = 0.05
DECAY_THETA = 1.04
OXYGEN_HALF_SATURATION_MG_L = 0.5
CARBON_DO_FLOOR_MG_L = 0.8
IDLE_DO_FLOOR_MG_L = 0.3
ASSUMED_OTE_PCT = 25.0
NO_LOAD_POWER_FRACTION = 0.2
MAX_STAGING_BLOWERS = 16


def _available_blowers(store: Store, plant_code: str) -> list[Row]:
    return [
        blower
        for blower in blower_opt.list_blowers(store, plant_code)
        if blower["status"] in ("in_service", "standby")
    ]


def recommend_setpoint(
    store: Store,
    plant_code: str,
    bod_load_kg_d: float,
    nitrogen_load_kg_d: float,
    temperature_c: float,
    *,
    srt_days: float = 10.0,
    current_do_mg_l: float | None = None,
    tariff_millicents_per_kwh: int = 0,
) -> Row:
    """DO setpoint and air/power duty for a stated load and sludge age."""
    bod = specs.require_non_negative(bod_load_kg_d, "bod_load_kg_d")
    nitrogen = specs.require_non_negative(nitrogen_load_kg_d, "nitrogen_load_kg_d")
    temperature = blower_opt.bounded_measurement(temperature_c, "temperature_c", 40.0)
    srt = specs.require_positive_at_most(srt_days, "srt_days", 100.0)
    current = (
        blower_opt.bounded_measurement(current_do_mg_l, "current_do_mg_l", 20.0)
        if current_do_mg_l is not None
        else None
    )
    tariff = specs.require_non_negative_int(tariff_millicents_per_kwh, "tariff_millicents_per_kwh")
    plant = plants.get_plant(store, plant_code)
    blowers = _available_blowers(store, str(plant["code"]))
    demand = blower_opt.oxygen_demand_kg(bod, nitrogen)
    mu_max = NITRIFIER_MU_MAX_20_PER_DAY * NITRIFIER_THETA ** (temperature - 20.0)
    decay = NITRIFIER_DECAY_20_PER_DAY * DECAY_THETA ** (temperature - 20.0)
    needed_growth = 1.0 / srt + decay
    saturation = blower_opt.do_saturation_mg_l(temperature)
    flags: list[str] = []
    nitrification_do: float | None = None
    if nitrogen > 0:
        if needed_growth >= mu_max:
            flags.append("nitrification_not_sustainable_at_srt")
        else:
            nitrification_do = (
                OXYGEN_HALF_SATURATION_MG_L * needed_growth / (mu_max - needed_growth)
            )
    floor = CARBON_DO_FLOOR_MG_L if bod > 0 else IDLE_DO_FLOOR_MG_L
    if demand == 0:
        flags.append("no_load")
    recommended = None
    if "nitrification_not_sustainable_at_srt" not in flags:
        recommended = max(floor, nitrification_do or 0.0)
        if recommended > 0.8 * saturation:
            flags.append("setpoint_near_saturation")
    if blowers:
        ote_pct = sum(
            float(b["design_ote_pct"]) * float(b["rated_airflow_nm3_h"]) for b in blowers
        ) / sum(float(b["rated_airflow_nm3_h"]) for b in blowers)
        kw_per_nm3_h = sum(float(b["rated_power_kw"]) for b in blowers) / sum(
            float(b["rated_airflow_nm3_h"]) for b in blowers
        )
    else:
        ote_pct = ASSUMED_OTE_PCT
        kw_per_nm3_h = None
        flags.append("no_blowers_registered")
    required_airflow = demand / (24.0 * blower_opt.O2_KG_PER_NM3_AIR * ote_pct / 100.0)
    capacity = sum(float(b["rated_airflow_nm3_h"]) for b in blowers)
    if blowers and required_airflow > capacity:
        flags.append("required_airflow_above_capacity")
    estimated_power = required_airflow * kw_per_nm3_h if kw_per_nm3_h is not None else None
    payload: Row = {
        "plant_code": plant["code"],
        "bod_load_kg_d": bod,
        "nitrogen_load_kg_d": nitrogen,
        "temperature_c": temperature,
        "srt_days": srt,
        "oxygen_demand_kg_d": round(demand, 3),
        "nitrifier_mu_max_per_day": round(mu_max, 4),
        "required_growth_per_day": round(needed_growth, 4),
        "nitrification_do_mg_l": round(nitrification_do, 3) if nitrification_do else None,
        "recommended_do_mg_l": round(recommended, 3) if recommended is not None else None,
        "do_saturation_mg_l": round(saturation, 3),
        "design_ote_pct_used": round(ote_pct, 2),
        "required_airflow_nm3_h": round(required_airflow, 2),
        "available_capacity_nm3_h": round(capacity, 2),
        "capacity_covers_load": required_airflow <= capacity if blowers else None,
        "estimated_power_kw": round(estimated_power, 3) if estimated_power is not None else None,
        "estimated_energy_kwh_d": round(estimated_power * 24.0, 3)
        if estimated_power is not None
        else None,
        "estimated_cost_cents_d": round(estimated_power * 24.0 * tariff / 1000.0)
        if estimated_power is not None
        else None,
        "flags": flags,
        "partial": recommended is None or not blowers or demand == 0,
    }
    if current is not None and recommended is not None:
        payload["current_do_mg_l"] = current
        if current > recommended * 1.25 and current - recommended > 0.3:
            flags.append("over_aeration")
            if current < saturation:
                saving_fraction = 1.0 - (saturation - current) / (saturation - recommended)
                payload["estimated_saving_pct"] = round(100.0 * saving_fraction, 2)
                if estimated_power is not None:
                    saving_kwh = estimated_power * 24.0 * saving_fraction / (1.0 - saving_fraction)
                    payload["estimated_saving_kwh_d"] = round(saving_kwh, 3)
                    payload["estimated_saving_cents_d"] = round(saving_kwh * tariff / 1000.0)
        elif current < recommended * 0.8:
            flags.append("under_aeration")
        else:
            flags.append("do_near_setpoint")
    return payload


def _subset_power(subset: tuple[Row, ...], required_airflow: float) -> float | None:
    """Power for a subset at proportional loading, None if infeasible."""
    rated = sum(float(b["rated_airflow_nm3_h"]) for b in subset)
    if required_airflow > rated:
        return None
    fraction = required_airflow / rated
    for blower in subset:
        if fraction * 100.0 < float(blower["min_turndown_pct"]):
            return None
    return sum(
        float(b["rated_power_kw"])
        * (NO_LOAD_POWER_FRACTION + (1.0 - NO_LOAD_POWER_FRACTION) * fraction)
        for b in subset
    )


def _staging_detail(subset: tuple[Row, ...], required_airflow: float, power_kw: float) -> Row:
    rated = sum(float(b["rated_airflow_nm3_h"]) for b in subset)
    fraction = required_airflow / rated
    return {
        "blowers": [
            {
                "code": b["code"],
                "airflow_nm3_h": round(fraction * float(b["rated_airflow_nm3_h"]), 2),
                "load_pct": round(100.0 * fraction, 2),
                "power_kw": round(
                    float(b["rated_power_kw"])
                    * (NO_LOAD_POWER_FRACTION + (1.0 - NO_LOAD_POWER_FRACTION) * fraction),
                    3,
                ),
            }
            for b in subset
        ],
        "total_power_kw": round(power_kw, 3),
        "energy_kwh_d": round(power_kw * 24.0, 3),
    }


def staging_analysis(
    store: Store,
    plant_code: str,
    required_airflow_nm3_h: float,
    *,
    current_blowers: str | None = None,
    tariff_millicents_per_kwh: int = 0,
) -> Row:
    """Cheapest feasible blower combination for a required airflow."""
    required = specs.require_positive(required_airflow_nm3_h, "required_airflow_nm3_h")
    tariff = specs.require_non_negative_int(tariff_millicents_per_kwh, "tariff_millicents_per_kwh")
    plant = plants.get_plant(store, plant_code)
    available = _available_blowers(store, str(plant["code"]))
    if len(available) > MAX_STAGING_BLOWERS:
        raise invalid(
            "plant", f"exact staging supports at most {MAX_STAGING_BLOWERS} available blowers"
        )
    rated_total = sum(float(b["rated_airflow_nm3_h"]) for b in available)
    minimum_total = sum(
        float(b["rated_airflow_nm3_h"]) * float(b["min_turndown_pct"]) / 100.0 for b in available
    )
    best: tuple[float, int, tuple[str, ...], tuple[Row, ...]] | None = None
    feasible = 0
    for size in range(1, len(available) + 1):
        for subset in combinations(available, size):
            power = _subset_power(subset, required)
            if power is None:
                continue
            feasible += 1
            candidate = (power, size, tuple(str(b["code"]) for b in subset), subset)
            if best is None or candidate[:3] < best[:3]:
                best = candidate
    flags: list[str] = []
    if not available:
        flags.append("no_blowers_registered")
    elif required > rated_total:
        flags.append("required_airflow_above_capacity")
    elif best is None:
        flags.append("below_minimum_turndown")
    payload: Row = {
        "plant_code": plant["code"],
        "required_airflow_nm3_h": required,
        "available_blowers": [b["code"] for b in available],
        "rated_capacity_nm3_h": round(rated_total, 2),
        "minimum_stable_airflow_nm3_h": round(
            min(
                (
                    float(b["rated_airflow_nm3_h"]) * float(b["min_turndown_pct"]) / 100.0
                    for b in available
                ),
                default=0.0,
            ),
            2,
        ),
        "plant_turndown_ratio": round(rated_total / minimum_total, 3) if minimum_total else None,
        "feasible_combinations": feasible,
        "recommended": None,
        "flags": flags,
        "partial": best is None,
    }
    if best is not None:
        detail = _staging_detail(best[3], required, best[0])
        detail["cost_cents_d"] = round(best[0] * 24.0 * tariff / 1000.0)
        payload["recommended"] = detail
    if current_blowers:
        codes = [specs.require_code(part, "current_blowers") for part in current_blowers.split(",")]
        if len(set(codes)) != len(codes):
            raise invalid("current_blowers", "must not repeat a blower")
        by_code = {str(b["code"]): b for b in available}
        unknown = [code for code in codes if code not in by_code]
        if unknown:
            raise invalid("current_blowers", f"not available at this plant: {', '.join(unknown)}")
        subset = tuple(by_code[code] for code in codes)
        power = _subset_power(subset, required)
        if power is None:
            payload["current"] = {"blowers": codes, "feasible": False}
            flags.append("current_staging_infeasible")
            payload["partial"] = True
        else:
            detail = _staging_detail(subset, required, power)
            detail["feasible"] = True
            detail["cost_cents_d"] = round(power * 24.0 * tariff / 1000.0)
            payload["current"] = detail
            if best is not None:
                saving_kwh = (power - best[0]) * 24.0
                payload["saving_kwh_d"] = round(saving_kwh, 3)
                payload["saving_cents_d"] = round(saving_kwh * tariff / 1000.0)
                if saving_kwh > 0:
                    flags.append("restaging_saves_energy")
    return payload
