"""Sludge age, MLSS inventory and wasting control.

Solids retention time is the master variable of activated
sludge: too short washes out nitrifiers, too long wastes
aeration and invites filamentous bulking. SRT here is computed
the honest way, inventory divided by all solids leaving
(wasted plus effluent), with F:M ratio, volatile fraction and
SVI alongside so a wasting decision sees its consequences.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store, require_actor

MIN_SRT_NITRIFICATION_DAYS = 8.0
MAX_SRT_DAYS = 30.0
SVI_BULKING_ML_G = 150.0
FM_LOW = 0.05
FM_HIGH = 0.5


def _solids_kg(flow_m3d: float, concentration_mg_l: float) -> float:
    return flow_m3d * concentration_mg_l / 1000.0


def _verdict(row: dict[str, Any]) -> dict[str, Any]:
    inventory = _solids_kg(float(row["basin_volume_m3"]), float(row["mlss_mg_l"]))
    waste_solids = row["waste_solids_mg_l"]
    wasted = _solids_kg(
        float(row["waste_flow_m3d"]),
        float(waste_solids) if waste_solids is not None else float(row["mlss_mg_l"]),
    )
    effluent_tss = row["effluent_tss_mg_l"]
    effluent_loss = (
        _solids_kg(float(row["effluent_flow_m3d"]), float(effluent_tss))
        if effluent_tss is not None
        else 0.0
    )
    leaving = wasted + effluent_loss
    srt = inventory / leaving if leaving else None
    mlvss = row["mlvss_mg_l"]
    volatile_inventory = (
        _solids_kg(float(row["basin_volume_m3"]), float(mlvss)) if mlvss is not None else None
    )
    bod = row["influent_bod_kg"]
    fm = float(bod) / volatile_inventory if bod is not None and volatile_inventory else None
    problems: list[str] = []
    if srt is not None and srt < MIN_SRT_NITRIFICATION_DAYS:
        problems.append("srt_below_nitrification_minimum")
    if srt is not None and srt > MAX_SRT_DAYS:
        problems.append("srt_excessive")
    svi = row["svi_ml_g"]
    if svi is not None and float(svi) > SVI_BULKING_ML_G:
        problems.append("bulking_risk_svi_high")
    if fm is not None and fm < FM_LOW:
        problems.append("food_to_mass_low")
    if fm is not None and fm > FM_HIGH:
        problems.append("food_to_mass_high")
    return {
        "solids_inventory_kg": round(inventory, 1),
        "wasted_solids_kg": round(wasted, 1),
        "effluent_solids_kg": round(effluent_loss, 1),
        "srt_days": round(srt, 2) if srt is not None else None,
        "volatile_fraction_pct": ranking.pct(float(mlvss), float(row["mlss_mg_l"]))
        if mlvss is not None
        else None,
        "food_to_mass_ratio": round(fm, 3) if fm is not None else None,
        "problems": problems,
        "performing": not problems,
    }


def record_reading(
    store: Store,
    actor: str | None,
    plant_code: str,
    read_on: str,
    basin_volume_m3: float,
    mlss_mg_l: float,
    waste_flow_m3d: float,
    effluent_flow_m3d: float,
    *,
    mlvss_mg_l: float | None = None,
    waste_solids_mg_l: float | None = None,
    effluent_tss_mg_l: float | None = None,
    influent_bod_kg: float | None = None,
    ras_flow_m3d: float | None = None,
    ras_solids_mg_l: float | None = None,
    svi_ml_g: float | None = None,
    temperature_c: float = 15.0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    day = specs.parse_date(read_on, "read_on").isoformat()
    values: dict[str, Any] = {
        "basin_volume_m3": specs.require_positive(basin_volume_m3, "basin_volume_m3"),
        "mlss_mg_l": specs.require_non_negative(mlss_mg_l, "mlss_mg_l"),
        "waste_flow_m3d": specs.require_non_negative(waste_flow_m3d, "waste_flow_m3d"),
        "effluent_flow_m3d": specs.require_non_negative(effluent_flow_m3d, "effluent_flow_m3d"),
    }
    if mlvss_mg_l is not None and mlvss_mg_l > values["mlss_mg_l"]:
        raise invalid("mlvss_mg_l", "volatile solids are part of MLSS")
    temperature = specs.require_non_negative(temperature_c, "temperature_c")
    if temperature > 40.0:
        raise invalid("temperature_c", "must be between 0 and 40")
    values.update(
        specs.optional_non_negative(
            {
                "mlvss_mg_l": mlvss_mg_l,
                "waste_solids_mg_l": waste_solids_mg_l,
                "effluent_tss_mg_l": effluent_tss_mg_l,
                "influent_bod_kg": influent_bod_kg,
                "ras_flow_m3d": ras_flow_m3d,
                "ras_solids_mg_l": ras_solids_mg_l,
                "svi_ml_g": svi_ml_g,
            }
        )
    )
    values["temperature_c"] = temperature
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        store.insert_daily(
            "sludge_age_readings", "sludge age reading", str(plant["code"]), "read_on", day, values
        )
        store.audit(actor, "record", "sludge_age", str(plant["code"]), day)
    row = {"plant_code": plant["code"], "read_on": day, **values}
    return {**row, **_verdict(row)}


def list_readings(
    store: Store, plant_code: str | None = None, since: str | None = None, until: str | None = None
) -> list[dict[str, Any]]:
    return ranking.list_daily_verdicts(
        store, "sludge_age_readings", _verdict, plant_code, since, until
    )


def sludge_age_summary(
    store: Store, plant_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Mean SRT, inventory trend and problem days over a period."""
    plant = plants.get_plant(store, plant_code)
    days = list_readings(store, str(plant["code"]), since, until)
    srts = [float(day["srt_days"]) for day in days if day["srt_days"] is not None]
    return {
        "plant_code": plant["code"],
        **ranking.compliance_fields([{**day, "compliant": day["performing"]} for day in days]),
        "mean_srt_days": ranking.mean(srts, 2),
        "latest_srt_days": srts[0] if srts else None,
        "mean_mlss_mg_l": ranking.mean(ranking.field_values(days, "mlss_mg_l"), 0),
        "mean_inventory_kg": ranking.mean(ranking.field_values(days, "solids_inventory_kg"), 1),
        "total_wasted_kg": ranking.total(days, "wasted_solids_kg", 1),
        "low_srt_days": ranking.problem_days(days, "srt_below_nitrification_minimum"),
        "bulking_days": ranking.problem_days(days, "bulking_risk_svi_high"),
        "partial": not days,
    }


def sludge_age_trend(store: Store, plant_code: str) -> dict[str, Any]:
    """Monthly mean SRT and MLSS."""
    plant = plants.get_plant(store, plant_code)
    days = list_readings(store, str(plant["code"]))
    entries = [
        {
            "month": month,
            "days": len(rows),
            "mean_srt_days": ranking.mean(
                [float(row["srt_days"]) for row in rows if row["srt_days"] is not None], 2
            ),
            "mean_mlss_mg_l": ranking.mean(ranking.field_values(rows, "mlss_mg_l"), 0),
            "wasted_kg": ranking.total(rows, "wasted_solids_kg", 1),
        }
        for month, rows in ranking.monthly_groups(days)
    ]
    return {"plant_code": plant["code"], "months": entries, "partial": not entries}


def wasting_plan(store: Store, plant_code: str, target_srt_days: float) -> dict[str, Any]:
    """Waste flow needed to hold a target SRT at today's inventory.

    Solves inventory / target SRT for total solids leaving, then
    subtracts measured effluent loss; the remainder must leave
    as waste sludge at the measured waste concentration.
    """
    target = specs.require_positive(target_srt_days, "target_srt_days")
    plant = plants.get_plant(store, plant_code)
    days = list_readings(store, str(plant["code"]))
    if not days:
        return {"plant_code": plant["code"], "partial": True}
    latest = days[0]
    inventory = float(latest["solids_inventory_kg"])
    required_leaving = inventory / target
    waste_needed_kg = max(required_leaving - float(latest["effluent_solids_kg"]), 0.0)
    concentration = latest["waste_solids_mg_l"] or latest["mlss_mg_l"]
    waste_flow = waste_needed_kg * 1000.0 / float(concentration) if float(concentration) else None
    return {
        "plant_code": plant["code"],
        "based_on": latest["read_on"],
        "inventory_kg": inventory,
        "current_srt_days": latest["srt_days"],
        "target_srt_days": target,
        "required_solids_leaving_kg_per_day": round(required_leaving, 1),
        "waste_solids_needed_kg_per_day": round(waste_needed_kg, 1),
        "waste_flow_m3d": round(waste_flow, 1) if waste_flow is not None else None,
        "current_waste_flow_m3d": latest["waste_flow_m3d"],
        "partial": waste_flow is None,
    }


def compare_plants(store: Store, since: str, until: str) -> dict[str, Any]:
    """Rank plants by mean SRT over a shared period."""
    return ranking.compare_plants(
        store, since, until, sludge_age_summary, "mean_srt_days", "highest_srt"
    )
