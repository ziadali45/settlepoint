"""DBP compliance reporting: LRAA and formation correlation.

Locations and species results live in ``dbp``; this module owns
the locational running annual average judged against its limits
and the correlation of totals with their formation drivers.
"""

from __future__ import annotations

from settlepoint import entity_readings, plants, ranking, specs
from settlepoint.dbp import HAA5_LIMIT_UG_L, TTHM_LIMIT_UG_L, Row, get_location, list_results
from settlepoint.store import Store


def _quarter(day: str) -> str:
    year, month = int(day[:4]), int(day[5:7])
    return f"{year}-Q{(month - 1) // 3 + 1}"


def lraa(store: Store, location_code: str, as_of: str | None = None) -> Row:
    """Locational running annual average over the last four quarters.

    Each calendar quarter contributes its mean, and the LRAA is
    the mean of those quarterly means. Fewer than four quarters
    with results is partial and the average is still stated for
    the quarters present, never silently annualised.
    """
    reference = specs.as_of_day(as_of)
    location = get_location(store, location_code)
    results = [
        r
        for r in list_results(store, str(location["code"]))
        if str(r["sampled_on"]) <= reference.isoformat()
    ]
    quarters: dict[str, list[Row]] = {}
    for result in results:
        quarters.setdefault(_quarter(str(result["sampled_on"])), []).append(result)
    recent = sorted(quarters)[-4:]
    entries = [
        {
            "quarter": quarter,
            "results": len(quarters[quarter]),
            "mean_tthm_ug_l": ranking.mean(ranking.field_values(quarters[quarter], "tthm_ug_l"), 3),
            "mean_haa5_ug_l": ranking.mean(ranking.field_values(quarters[quarter], "haa5_ug_l"), 3),
        }
        for quarter in recent
    ]
    tthm = ranking.mean(ranking.field_values(entries, "mean_tthm_ug_l"), 3)
    haa5 = ranking.mean(ranking.field_values(entries, "mean_haa5_ug_l"), 3)
    problems = []
    if tthm is not None and tthm > TTHM_LIMIT_UG_L:
        problems.append("tthm_lraa_above_limit")
    if haa5 is not None and haa5 > HAA5_LIMIT_UG_L:
        problems.append("haa5_lraa_above_limit")
    return {
        "location_code": location["code"],
        "plant_code": location["plant_code"],
        "as_of": reference.isoformat(),
        "quarters": entries,
        "quarters_present": len(entries),
        "tthm_lraa_ug_l": tthm,
        "haa5_lraa_ug_l": haa5,
        "tthm_limit_ug_l": TTHM_LIMIT_UG_L,
        "haa5_limit_ug_l": HAA5_LIMIT_UG_L,
        "tthm_fraction_of_limit": round(tthm / TTHM_LIMIT_UG_L, 4) if tthm is not None else None,
        "haa5_fraction_of_limit": round(haa5 / HAA5_LIMIT_UG_L, 4) if haa5 is not None else None,
        **entity_readings.verdict_fields(problems),
        "partial": len(entries) < 4,
    }


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    mean_x = sum(xs) / len(xs)
    mean_y = sum(ys) / len(ys)
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys, strict=True))
    spread = (sum((x - mean_x) ** 2 for x in xs) * sum((y - mean_y) ** 2 for y in ys)) ** 0.5
    return round(numerator / spread, 4) if spread else None


def formation(store: Store, plant_code: str, since: str, until: str) -> Row:
    """Correlate DBP formation with dose, residual and TOC.

    Pearson r per driver for total THM and HAA5; fewer than three
    results, or a driver with no spread, gives ``None`` rather
    than a fabricated zero correlation.
    """
    start, end = specs.require_date_range(since, until)
    plant = plants.get_plant(store, plant_code)
    results = list_results(store, None, str(plant["code"]), start, end)
    drivers = ("dose_mg_l", "residual_mg_l", "toc_mg_l", "temperature_c", "ph")
    correlations = {
        driver: {
            "tthm_r": _pearson(
                ranking.field_values(results, driver), ranking.field_values(results, "tthm_ug_l")
            ),
            "haa5_r": _pearson(
                ranking.field_values(results, driver), ranking.field_values(results, "haa5_ug_l")
            ),
        }
        for driver in drivers
    }
    strongest: str | None = None
    strongest_r = 0.0
    for driver in drivers:
        value = correlations[driver]["tthm_r"]
        if value is not None and (strongest is None or abs(value) > abs(strongest_r)):
            strongest = driver
            strongest_r = value
    return {
        "plant_code": plant["code"],
        "since": start,
        "until": end,
        "results": len(results),
        "mean_tthm_ug_l": ranking.mean(ranking.field_values(results, "tthm_ug_l"), 3),
        "mean_haa5_ug_l": ranking.mean(ranking.field_values(results, "haa5_ug_l"), 3),
        "mean_dose_mg_l": ranking.mean(ranking.field_values(results, "dose_mg_l"), 3),
        "mean_residual_mg_l": ranking.mean(ranking.field_values(results, "residual_mg_l"), 3),
        "mean_toc_mg_l": ranking.mean(ranking.field_values(results, "toc_mg_l"), 3),
        "correlations": correlations,
        "strongest_tthm_driver": strongest,
        "partial": len(results) < 3,
    }
