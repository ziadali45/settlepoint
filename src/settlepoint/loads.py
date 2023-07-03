"""Pollutant load accounting: mass in, mass out, mass removed.

Concentration alone misleads: a dilute high-flow day can carry more
pollutant than a concentrated low-flow day. Load pairs each sample
result with that day's recorded flow (kg/day = mg/L x m3/day / 1000)
and aggregates influent versus effluent mass, removal efficiency by
mass, and population equivalent from BOD load at 60 g per person per
day. Days with a result but no flow reading are counted as unpaired
rather than silently dropped or assigned a fictional flow.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.plants import get_plant
from settlepoint.store import Store

# Grams of BOD5 per person per day, the standard PE definition.
BOD_PER_PERSON_G_D = 60.0


def daily_load_kg(concentration_mg_l: float, flow_m3d: float) -> float:
    """Mass load for one day: mg/L x m3/day / 1000 = kg/day."""
    concentration = specs.require_non_negative(concentration_mg_l, "concentration_mg_l")
    flow = specs.require_non_negative(flow_m3d, "flow_m3d")
    return concentration * flow / 1000.0


def _paired_series(
    store: Store, plant_code: str, point: str, parameter: str, since: str | None, until: str | None
) -> list[dict[str, Any]]:
    rows = store.query_all(
        "SELECT date(s.sampled_at) AS sampled_on, r.value AS concentration, f.flow_m3"
        " FROM samples s"
        " JOIN lab_results r ON r.sample_code = s.code"
        " LEFT JOIN flow_readings f"
        "   ON f.plant_code = s.plant_code AND f.reading_date = date(s.sampled_at)"
        " WHERE s.plant_code = ? AND s.point = ? AND r.parameter = ?"
        " AND (? IS NULL OR date(s.sampled_at) >= ?)"
        " AND (? IS NULL OR date(s.sampled_at) <= ?)"
        " ORDER BY sampled_on, s.code",
        (plant_code, point, parameter, *specs.optional_date_range(since, until)),
    )
    series = []
    for row in rows:
        flow = row["flow_m3"]
        series.append(
            {
                "sampled_on": row["sampled_on"],
                "concentration_mg_l": float(row["concentration"]),
                "flow_m3d": float(flow) if flow is not None else None,
                "load_kg_d": round(daily_load_kg(float(row["concentration"]), float(flow)), 4)
                if flow is not None
                else None,
            }
        )
    return series


def _summarise(series: list[dict[str, Any]]) -> dict[str, Any]:
    paired = [row for row in series if row["load_kg_d"] is not None]
    loads = [float(row["load_kg_d"]) for row in paired]
    flows = [float(row["flow_m3d"]) for row in paired]
    total_load = sum(loads)
    total_flow = sum(flows)
    return {
        "samples": len(series),
        "paired_days": len(paired),
        "unpaired_days": len(series) - len(paired),
        "mean_load_kg_d": round(total_load / len(loads), 4) if loads else None,
        "peak_load_kg_d": round(max(loads), 4) if loads else None,
        "total_load_kg": round(total_load, 4),
        # Flow-weighted concentration: total mass over total volume.
        "flow_weighted_mg_l": round(1000.0 * total_load / total_flow, 4) if total_flow else None,
    }


def load_report(
    store: Store,
    plant_code: str,
    parameter: str,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Influent/effluent mass balance for one parameter at one plant."""
    plant = get_plant(store, plant_code)
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    influent = _paired_series(store, str(plant["code"]), "influent", parameter, since, until)
    effluent = _paired_series(store, str(plant["code"]), "effluent", parameter, since, until)
    in_summary = _summarise(influent)
    out_summary = _summarise(effluent)
    mean_in = in_summary["mean_load_kg_d"]
    mean_out = out_summary["mean_load_kg_d"]
    removal = None
    if mean_in and mean_out is not None:
        removal = round(100.0 * (mean_in - mean_out) / mean_in, 2)
    population_equivalent = None
    if parameter == "bod5" and mean_in is not None:
        population_equivalent = round(mean_in * 1000.0 / BOD_PER_PERSON_G_D, 1)
    return {
        "plant_code": plant["code"],
        "parameter": parameter,
        "since": since,
        "until": until,
        "influent": {**in_summary, "series": influent},
        "effluent": {**out_summary, "series": effluent},
        "removed_kg_d": round(mean_in - mean_out, 4)
        if mean_in is not None and mean_out is not None
        else None,
        "removal_efficiency_pct": removal,
        "population_equivalent": population_equivalent,
        "partial": in_summary["paired_days"] == 0 or out_summary["paired_days"] == 0,
    }
