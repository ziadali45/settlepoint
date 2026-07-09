"""Nutrient removal process control: nitrogen, phosphorus, alkalinity.

Biological nutrient removal fails quietly: cold liquor slows
nitrification, a low carbon-to-nitrogen ratio starves
denitrification, and alkalinity consumed by nitrification
(7.14 mg as CaCO3 per mg ammonia-N oxidised, half returned by
denitrification at 3.57) can crash pH before effluent ammonia
moves. Daily influent/effluent pairs are judged against the
plant target in force that day, with the stated stoichiometric
constants named in the output rather than buried.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entity_readings, plants, ranking, specs
from settlepoint.errors import duplicate, invalid
from settlepoint.store import Store, require_actor

ALKALINITY_PER_N_OXIDISED = 7.14
ALKALINITY_PER_N_DENITRIFIED = 3.57
MIN_COD_TO_TN = 4.0
COLD_NITRIFICATION_C = 12.0
MIN_RESIDUAL_ALKALINITY_MG_L = 50.0
# Ferric iron to phosphorus molar ratio for chemical P removal.
FE_TO_P_MOLAR = 1.5
FE_ATOMIC_MASS = 55.85
P_ATOMIC_MASS = 30.97
# COD needed per mg nitrate-N denitrified, practical with yield.
COD_PER_N_DENITRIFIED = 4.5


def set_target(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    effective_from: str,
    tn_limit_mg_l: float,
    tp_limit_mg_l: float,
    ammonia_limit_mg_l: float,
    *,
    note: str = "",
) -> dict[str, Any]:
    """Record the effluent nutrient limits in force from a date."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(effective_from, "effective_from").isoformat()
    limits = {
        "tn_limit_mg_l": specs.require_positive(tn_limit_mg_l, "tn_limit_mg_l"),
        "tp_limit_mg_l": specs.require_positive(tp_limit_mg_l, "tp_limit_mg_l"),
        "ammonia_limit_mg_l": specs.require_positive(ammonia_limit_mg_l, "ammonia_limit_mg_l"),
    }
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("nutrient_targets", code):
            raise duplicate("nutrient target", code)
        store.execute(
            "INSERT INTO nutrient_targets (code, plant_code, effective_from,"
            " tn_limit_mg_l, tp_limit_mg_l, ammonia_limit_mg_l, note, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                code,
                plant["code"],
                day,
                limits["tn_limit_mg_l"],
                limits["tp_limit_mg_l"],
                limits["ammonia_limit_mg_l"],
                note.strip(),
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "nutrient_target", code, str(plant["code"]))
    return store.fetch_code("nutrient_targets", "nutrient target", code)


def list_targets(store: Store, plant_code: str | None = None) -> list[dict[str, Any]]:
    plant = specs.optional_code(plant_code, "plant")
    return store.query_all(
        "SELECT * FROM nutrient_targets WHERE (? IS NULL OR plant_code = ?)"
        " ORDER BY plant_code, effective_from, code",
        (plant, plant),
    )


def target_on(store: Store, plant_code: str, day: str) -> dict[str, Any] | None:
    """The target in force on a day: latest effective on or before it."""
    return store.query_one(
        "SELECT * FROM nutrient_targets WHERE plant_code = ? AND effective_from <= ?"
        " ORDER BY effective_from DESC, code DESC LIMIT 1",
        (plant_code, day),
    )


def _load_kg(flow_m3d: float, concentration_mg_l: float) -> float:
    return flow_m3d * concentration_mg_l / 1000.0


def _verdict(row: dict[str, Any], target: dict[str, Any] | None) -> dict[str, Any]:
    flow = float(row["flow_m3d"])
    tn_in, tn_out = float(row["influent_tn_mg_l"]), float(row["effluent_tn_mg_l"])
    nh3_in = float(row["influent_ammonia_mg_l"])
    nh3_out = float(row["effluent_ammonia_mg_l"])
    tp_in, tp_out = float(row["influent_tp_mg_l"]), float(row["effluent_tp_mg_l"])
    oxidised = max(nh3_in - nh3_out, 0.0)
    denitrified = max(tn_in - tn_out - 0.0, 0.0)
    alkalinity_used = (
        ALKALINITY_PER_N_OXIDISED * oxidised - ALKALINITY_PER_N_DENITRIFIED * denitrified
    )
    problems: list[str] = []
    if target is not None:
        if tn_out > float(target["tn_limit_mg_l"]):
            problems.append("effluent_tn_above_target")
        if tp_out > float(target["tp_limit_mg_l"]):
            problems.append("effluent_tp_above_target")
        if nh3_out > float(target["ammonia_limit_mg_l"]):
            problems.append("effluent_ammonia_above_target")
    cod = row["influent_cod_mg_l"]
    cod_to_tn = float(cod) / tn_in if cod is not None and tn_in else None
    if cod_to_tn is not None and cod_to_tn < MIN_COD_TO_TN:
        problems.append("carbon_limited_denitrification")
    alkalinity = row["alkalinity_mg_l"]
    residual_alkalinity = float(alkalinity) - alkalinity_used if alkalinity is not None else None
    if residual_alkalinity is not None and residual_alkalinity < MIN_RESIDUAL_ALKALINITY_MG_L:
        problems.append("residual_alkalinity_low")
    if float(row["temperature_c"]) < COLD_NITRIFICATION_C and nh3_out > 1.0:
        problems.append("cold_nitrification_risk")
    anoxic_do = row["anoxic_do_mg_l"]
    if anoxic_do is not None and float(anoxic_do) > 0.5:
        problems.append("anoxic_zone_aerated")
    return {
        "tn_removal_pct": ranking.pct(tn_in - tn_out, tn_in),
        "tp_removal_pct": ranking.pct(tp_in - tp_out, tp_in),
        "ammonia_removal_pct": ranking.pct(nh3_in - nh3_out, nh3_in),
        "tn_removed_kg": round(_load_kg(flow, tn_in - tn_out), 2),
        "tp_removed_kg": round(_load_kg(flow, tp_in - tp_out), 3),
        "effluent_tn_kg": round(_load_kg(flow, tn_out), 2),
        "cod_to_tn_ratio": round(cod_to_tn, 2) if cod_to_tn is not None else None,
        "alkalinity_consumed_mg_l": round(alkalinity_used, 1),
        "residual_alkalinity_mg_l": round(residual_alkalinity, 1)
        if residual_alkalinity is not None
        else None,
        "target_code": target["code"] if target else None,
        **entity_readings.verdict_fields(problems),
    }


def record_reading(
    store: Store,
    actor: str | None,
    plant_code: str,
    reading_date: str,
    flow_m3d: float,
    influent_tn_mg_l: float,
    effluent_tn_mg_l: float,
    influent_ammonia_mg_l: float,
    effluent_ammonia_mg_l: float,
    influent_tp_mg_l: float,
    effluent_tp_mg_l: float,
    *,
    influent_cod_mg_l: float | None = None,
    temperature_c: float = 15.0,
    anoxic_do_mg_l: float | None = None,
    aerobic_do_mg_l: float | None = None,
    internal_recycle_ratio: float | None = None,
    carbon_dose_kg: float = 0.0,
    ferric_dose_kg: float = 0.0,
    alkalinity_mg_l: float | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(reading_date, "read_on").isoformat()
    required = {
        "flow_m3d": flow_m3d,
        "influent_tn_mg_l": influent_tn_mg_l,
        "effluent_tn_mg_l": effluent_tn_mg_l,
        "influent_ammonia_mg_l": influent_ammonia_mg_l,
        "effluent_ammonia_mg_l": effluent_ammonia_mg_l,
        "influent_tp_mg_l": influent_tp_mg_l,
        "effluent_tp_mg_l": effluent_tp_mg_l,
        "carbon_dose_kg": carbon_dose_kg,
        "ferric_dose_kg": ferric_dose_kg,
    }
    values: dict[str, Any] = {
        name: specs.require_non_negative(value, name) for name, value in required.items()
    }
    if values["influent_ammonia_mg_l"] > values["influent_tn_mg_l"]:
        raise invalid("influent_ammonia_mg_l", "ammonia is part of total nitrogen")
    temperature = specs.require_non_negative(temperature_c, "temperature_c")
    if temperature > 40.0:
        raise invalid("temperature_c", "must be between 0 and 40")
    values.update(
        specs.optional_non_negative(
            {
                "influent_cod_mg_l": influent_cod_mg_l,
                "anoxic_do_mg_l": anoxic_do_mg_l,
                "aerobic_do_mg_l": aerobic_do_mg_l,
                "internal_recycle_ratio": internal_recycle_ratio,
                "alkalinity_mg_l": alkalinity_mg_l,
            }
        )
    )
    values["temperature_c"] = temperature
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        store.insert_daily(
            "nutrient_readings", "nutrient reading", str(plant["code"]), "read_on", day, values
        )
        store.audit(actor, "record", "nutrients", str(plant["code"]), day)
        target = target_on(store, str(plant["code"]), day)
    row = {"plant_code": plant["code"], "read_on": day, **values}
    return {**row, **_verdict(row, target)}


def list_readings(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_daily("nutrient_readings", plant_code, since, until)
    targets = list_targets(store)
    enriched = []
    for row in rows:
        applicable = [
            target
            for target in targets
            if target["plant_code"] == row["plant_code"]
            and str(target["effective_from"]) <= str(row["read_on"])
        ]
        target = applicable[-1] if applicable else None
        enriched.append({**row, **_verdict(row, target)})
    return enriched


def nutrient_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Load-weighted removal, target compliance and chemical use."""
    plant = plants.get_plant(store, plant_code)
    days = list_readings(store, str(plant["code"]), since, until)

    def load(key: str) -> float:
        return sum(_load_kg(float(day["flow_m3d"]), float(day[key])) for day in days)

    tn_in, tn_out = load("influent_tn_mg_l"), load("effluent_tn_mg_l")
    tp_in, tp_out = load("influent_tp_mg_l"), load("effluent_tp_mg_l")
    return {
        "plant_code": plant["code"],
        **ranking.compliance_fields(days),
        "tn_load_in_kg": round(tn_in, 1),
        "tn_load_out_kg": round(tn_out, 1),
        "tn_removal_pct": ranking.pct(tn_in - tn_out, tn_in),
        "tp_removal_pct": ranking.pct(tp_in - tp_out, tp_in),
        "mean_effluent_tn_mg_l": ranking.mean(ranking.field_values(days, "effluent_tn_mg_l"), 2),
        "mean_effluent_tp_mg_l": ranking.mean(ranking.field_values(days, "effluent_tp_mg_l"), 3),
        "carbon_dose_kg": ranking.total(days, "carbon_dose_kg", 1),
        "ferric_dose_kg": ranking.total(days, "ferric_dose_kg", 1),
        "tn_breach_days": ranking.problem_days(days, "effluent_tn_above_target"),
        "tp_breach_days": ranking.problem_days(days, "effluent_tp_above_target"),
        "carbon_limited_days": ranking.problem_days(days, "carbon_limited_denitrification"),
        "alkalinity_low_days": ranking.problem_days(days, "residual_alkalinity_low"),
        "partial": not days,
    }


def nutrient_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly load-weighted TN/TP removal and compliance."""
    plant = plants.get_plant(store, plant_code)
    days = list_readings(store, str(plant["code"]))
    entries = []
    for month, rows in ranking.monthly_groups(days):
        tn_in = sum(
            _load_kg(float(row["flow_m3d"]), float(row["influent_tn_mg_l"])) for row in rows
        )
        tn_out = sum(
            _load_kg(float(row["flow_m3d"]), float(row["effluent_tn_mg_l"])) for row in rows
        )
        entries.append(
            {
                "month": month,
                **ranking.compliance_fields(rows),
                "tn_removal_pct": ranking.pct(tn_in - tn_out, tn_in),
                "mean_effluent_tn_mg_l": ranking.mean(
                    ranking.field_values(rows, "effluent_tn_mg_l"), 2
                ),
                "carbon_dose_kg": ranking.total(rows, "carbon_dose_kg", 1),
                "ferric_dose_kg": ranking.total(rows, "ferric_dose_kg", 1),
            }
        )
    return {"plant_code": plant["code"], "months": entries, "partial": not entries}


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by load-weighted total nitrogen removal."""
    return ranking.compare_plants(
        store, since, until, nutrient_summary, "tn_removal_pct", "best_tn_removal"
    )


def dosing_plan(
    flow_m3d: float,
    influent_tn_mg_l: float,
    target_tn_mg_l: float,
    influent_cod_mg_l: float,
    influent_tp_mg_l: float,
    target_tp_mg_l: float,
    *,
    alkalinity_mg_l: float | None = None,
    ammonia_mg_l: float | None = None,
) -> dict[str, Any]:
    """Carbon, ferric and alkalinity needed to hit stated targets.

    Carbon covers the COD shortfall for denitrifying the nitrogen
    that must be removed; ferric uses the stated Fe:P molar
    ratio on the phosphorus to be precipitated. Both are planning
    estimates with constants named, not dose guarantees.
    """
    flow = specs.require_positive(flow_m3d, "flow_m3d")
    tn_in = specs.require_non_negative(influent_tn_mg_l, "influent_tn_mg_l")
    tn_target = specs.require_non_negative(target_tn_mg_l, "target_tn_mg_l")
    cod = specs.require_non_negative(influent_cod_mg_l, "influent_cod_mg_l")
    tp_in = specs.require_non_negative(influent_tp_mg_l, "influent_tp_mg_l")
    tp_target = specs.require_non_negative(target_tp_mg_l, "target_tp_mg_l")
    if tn_target > tn_in:
        raise invalid("target_tn_mg_l", "target exceeds influent; nothing to remove")
    if tp_target > tp_in:
        raise invalid("target_tp_mg_l", "target exceeds influent; nothing to remove")
    nitrogen_to_denitrify = tn_in - tn_target
    cod_needed = COD_PER_N_DENITRIFIED * nitrogen_to_denitrify
    cod_shortfall = max(cod_needed - cod, 0.0)
    phosphorus_to_remove = tp_in - tp_target
    ferric_mg_l = phosphorus_to_remove * FE_TO_P_MOLAR * FE_ATOMIC_MASS / P_ATOMIC_MASS
    plan: dict[str, Any] = {
        "flow_m3d": flow,
        "nitrogen_to_remove_mg_l": round(nitrogen_to_denitrify, 2),
        "cod_needed_mg_l": round(cod_needed, 1),
        "cod_shortfall_mg_l": round(cod_shortfall, 1),
        "carbon_as_cod_kg_per_day": round(_load_kg(flow, cod_shortfall), 1),
        "phosphorus_to_remove_mg_l": round(phosphorus_to_remove, 3),
        "ferric_iron_mg_l": round(ferric_mg_l, 2),
        "ferric_iron_kg_per_day": round(_load_kg(flow, ferric_mg_l), 1),
        "constants": {
            "cod_per_n_denitrified": COD_PER_N_DENITRIFIED,
            "fe_to_p_molar": FE_TO_P_MOLAR,
        },
    }
    if alkalinity_mg_l is not None and ammonia_mg_l is not None:
        alkalinity = specs.require_non_negative(alkalinity_mg_l, "alkalinity_mg_l")
        ammonia = specs.require_non_negative(ammonia_mg_l, "ammonia_mg_l")
        consumed = (
            ALKALINITY_PER_N_OXIDISED * ammonia
            - ALKALINITY_PER_N_DENITRIFIED * nitrogen_to_denitrify
        )
        residual = alkalinity - consumed
        plan["alkalinity_consumed_mg_l"] = round(consumed, 1)
        plan["residual_alkalinity_mg_l"] = round(residual, 1)
        plan["alkalinity_topup_mg_l"] = round(max(MIN_RESIDUAL_ALKALINITY_MG_L - residual, 0.0), 1)
    return plan


def cold_weather_outlook(
    store: Store, plant_code: str, forecast_temperature_c: float
) -> dict[str, Any]:
    """Nitrification headroom at a forecast temperature.

    Uses the plant's own recorded days near the forecast
    temperature (within 2 C) rather than a generic rate model:
    if the works has never run that cold, the answer is partial.
    """
    plant = plants.get_plant(store, plant_code)
    temperature = specs.require_non_negative(forecast_temperature_c, "forecast_temperature_c")
    if temperature > 40.0:
        raise invalid("forecast_temperature_c", "must be between 0 and 40")
    days = list_readings(store, str(plant["code"]))
    similar = [day for day in days if abs(float(day["temperature_c"]) - temperature) <= 2.0]
    ammonia_out = ranking.field_values(similar, "effluent_ammonia_mg_l")
    return {
        "plant_code": plant["code"],
        "forecast_temperature_c": temperature,
        "similar_days": len(similar),
        "mean_effluent_ammonia_mg_l": ranking.mean(ammonia_out, 2),
        "worst_effluent_ammonia_mg_l": round(max(ammonia_out), 2) if ammonia_out else None,
        "cold_risk_days": ranking.problem_days(similar, "cold_nitrification_risk"),
        "partial": not similar,
    }
