"""Catchment growth and load forecasting.

Population equivalent is a snapshot; planning needs the trajectory.
This module projects a catchment's population, dry-weather flow and
BOD load under compound growth plus a fixed annual development
allowance, and finds the year the peak dry-weather flow reaches the
catchment's pipe bottleneck or its plant's design flow. Scenarios
are explicit inputs, stated in the output, so two runs with
different assumptions can be compared honestly.
"""

from __future__ import annotations

from typing import Any

from settlepoint import hydraulics, loads, specs
from settlepoint.errors import invalid
from settlepoint.network import get_catchment
from settlepoint.plants import get_plant
from settlepoint.store import Store


def _validate(growth_pct_per_year: float, development_pe_per_year: int, horizon_years: int) -> None:
    if growth_pct_per_year != growth_pct_per_year or abs(growth_pct_per_year) > 20:
        raise invalid("growth_pct_per_year", "must be between -20 and 20")
    if isinstance(development_pe_per_year, bool) or not isinstance(development_pe_per_year, int):
        raise invalid("development_pe_per_year", "must be a whole number")
    if development_pe_per_year < 0 or development_pe_per_year > 1_000_000:
        raise invalid("development_pe_per_year", "must be between 0 and 1000000")
    if horizon_years < 1 or horizon_years > 50:
        raise invalid("horizon_years", "must be between 1 and 50")


def _project_population(
    start_pe: int, growth_pct_per_year: float, development_pe_per_year: int, years: int
) -> float:
    population = float(start_pe)
    for _ in range(years):
        population = population * (1.0 + growth_pct_per_year / 100.0) + development_pe_per_year
    return population


def _flows(population: float) -> tuple[float, float, float]:
    average_dwf = population * hydraulics.PER_CAPITA_FLOW_L_D / 1000.0
    peak_dwf = average_dwf * hydraulics.PEAK_FACTOR
    bod_kg_d = population * loads.BOD_PER_PERSON_G_D / 1000.0
    return average_dwf, peak_dwf, bod_kg_d


def catchment_forecast(
    store: Store,
    catchment_code: str,
    *,
    growth_pct_per_year: float = 1.0,
    development_pe_per_year: int = 0,
    horizon_years: int = 20,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Year-by-year PE, DWF and BOD load against capacity ceilings."""
    _validate(growth_pct_per_year, development_pe_per_year, horizon_years)
    catchment = get_catchment(store, catchment_code)
    plant = get_plant(store, str(catchment["plant_code"]))
    capacity = hydraulics.catchment_capacity(store, str(catchment["code"]))
    bottleneck = capacity["bottleneck_capacity_m3d"]
    design_flow = float(plant["design_flow_m3d"])
    start_year = specs.as_of_day(as_of).year
    start_pe = int(catchment["population_equivalent"])
    series = []
    bottleneck_year: int | None = None
    design_year: int | None = None
    for offset in range(horizon_years + 1):
        population = _project_population(
            start_pe, growth_pct_per_year, development_pe_per_year, offset
        )
        average_dwf, peak_dwf, bod_kg_d = _flows(population)
        year = start_year + offset
        if bottleneck_year is None and bottleneck is not None and peak_dwf >= float(bottleneck):
            bottleneck_year = year
        if design_year is None and average_dwf >= design_flow:
            design_year = year
        series.append(
            {
                "year": year,
                "population_equivalent": round(population, 1),
                "average_dwf_m3d": round(average_dwf, 2),
                "peak_dwf_m3d": round(peak_dwf, 2),
                "bod_load_kg_d": round(bod_kg_d, 2),
                "bottleneck_utilisation_pct": round(100.0 * peak_dwf / float(bottleneck), 2)
                if bottleneck
                else None,
                "design_flow_utilisation_pct": round(100.0 * average_dwf / design_flow, 2),
            }
        )
    return {
        "catchment_code": catchment["code"],
        "plant_code": plant["code"],
        "start_year": start_year,
        "growth_pct_per_year": growth_pct_per_year,
        "development_pe_per_year": development_pe_per_year,
        "horizon_years": horizon_years,
        "per_capita_flow_l_d": hydraulics.PER_CAPITA_FLOW_L_D,
        "peak_factor": hydraulics.PEAK_FACTOR,
        "bottleneck_pipe": capacity["bottleneck_pipe"],
        "bottleneck_capacity_m3d": bottleneck,
        "plant_design_flow_m3d": design_flow,
        "series": series,
        "bottleneck_reached_year": bottleneck_year,
        "design_flow_reached_year": design_year,
        "partial": start_pe == 0 or bottleneck is None,
    }


def plant_growth_forecast(
    store: Store,
    plant_code: str,
    *,
    growth_pct_per_year: float = 1.0,
    development_pe_per_year: int = 0,
    horizon_years: int = 20,
    as_of: str | None = None,
) -> dict[str, Any]:
    """All of a plant's catchments grown together against design flow.

    The development allowance is split across catchments in
    proportion to current population, so the plant total grows by
    exactly the stated allowance rather than once per catchment.
    """
    _validate(growth_pct_per_year, development_pe_per_year, horizon_years)
    plant = get_plant(store, plant_code)
    catchments = store.query_all(
        "SELECT code, population_equivalent FROM catchments"
        " WHERE plant_code = ? AND status = 'active' ORDER BY code",
        (plant["code"],),
    )
    total_pe = sum(int(row["population_equivalent"]) for row in catchments)
    start_year = specs.as_of_day(as_of).year
    design_flow = float(plant["design_flow_m3d"])
    per_catchment = []
    for row in catchments:
        share = int(row["population_equivalent"]) / total_pe if total_pe else 0.0
        allowance = round(development_pe_per_year * share)
        per_catchment.append(
            catchment_forecast(
                store,
                str(row["code"]),
                growth_pct_per_year=growth_pct_per_year,
                development_pe_per_year=allowance,
                horizon_years=horizon_years,
                as_of=as_of,
            )
        )
    series = []
    design_year: int | None = None
    for offset in range(horizon_years + 1):
        population = sum(
            float(forecast["series"][offset]["population_equivalent"]) for forecast in per_catchment
        )
        average_dwf, peak_dwf, bod_kg_d = _flows(population)
        year = start_year + offset
        if design_year is None and average_dwf >= design_flow:
            design_year = year
        series.append(
            {
                "year": year,
                "population_equivalent": round(population, 1),
                "average_dwf_m3d": round(average_dwf, 2),
                "peak_dwf_m3d": round(peak_dwf, 2),
                "bod_load_kg_d": round(bod_kg_d, 2),
                "design_flow_utilisation_pct": round(100.0 * average_dwf / design_flow, 2),
            }
        )
    earliest_bottleneck = min(
        (
            forecast["bottleneck_reached_year"]
            for forecast in per_catchment
            if forecast["bottleneck_reached_year"] is not None
        ),
        default=None,
    )
    return {
        "plant_code": plant["code"],
        "start_year": start_year,
        "growth_pct_per_year": growth_pct_per_year,
        "development_pe_per_year": development_pe_per_year,
        "horizon_years": horizon_years,
        "plant_design_flow_m3d": design_flow,
        "catchments": [
            {
                "catchment_code": forecast["catchment_code"],
                "bottleneck_reached_year": forecast["bottleneck_reached_year"],
                "final_population_equivalent": forecast["series"][-1]["population_equivalent"],
                "partial": forecast["partial"],
            }
            for forecast in per_catchment
        ],
        "series": series,
        "design_flow_reached_year": design_year,
        "earliest_bottleneck_year": earliest_bottleneck,
        "partial": not catchments or total_pe == 0,
    }


def scenario_comparison(
    store: Store, catchment_code: str, *, horizon_years: int = 20, as_of: str | None = None
) -> dict[str, Any]:
    """Low, central and high growth scenarios side by side."""
    scenarios = []
    for name, growth, development in (("low", 0.0, 0), ("central", 1.0, 0), ("high", 2.5, 500)):
        forecast = catchment_forecast(
            store,
            catchment_code,
            growth_pct_per_year=growth,
            development_pe_per_year=development,
            horizon_years=horizon_years,
            as_of=as_of,
        )
        final = forecast["series"][-1]
        scenarios.append(
            {
                "scenario": name,
                "growth_pct_per_year": growth,
                "development_pe_per_year": development,
                "final_year": final["year"],
                "final_population_equivalent": final["population_equivalent"],
                "final_average_dwf_m3d": final["average_dwf_m3d"],
                "final_bod_load_kg_d": final["bod_load_kg_d"],
                "bottleneck_reached_year": forecast["bottleneck_reached_year"],
                "design_flow_reached_year": forecast["design_flow_reached_year"],
            }
        )
    return {
        "catchment_code": specs.require_code(catchment_code, "catchment"),
        "horizon_years": horizon_years,
        "scenarios": scenarios,
        "partial": any(scenario["bottleneck_reached_year"] is None for scenario in scenarios),
    }
