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
