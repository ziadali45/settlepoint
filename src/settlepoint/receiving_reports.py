"""Receiving-water reporting: site summaries, impact, trend, ranking.

Sites, limits and readings live in ``receiving``; every figure
here is derived from the recorded readings and the limit in
force on the sampled day, so reporting never restates a verdict.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, ranking, specs
from settlepoint.receiving import get_site, list_readings, list_sites
from settlepoint.store import Store


def _parameter_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    values = ranking.field_values(rows, "value")
    exceedances = sum(1 for row in rows if row["exceedance"])
    return {
        "readings": len(rows),
        "unit": rows[0]["unit"] if rows else None,
        "mean": ranking.mean(values, 3),
        "exceedances": exceedances,
        "max": round(max(values), 3) if values else None,
        "exceedance_pct": ranking.pct(exceedances, len(rows)),
    }


def _by_parameter(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        name: _parameter_stats([r for r in rows if r["parameter"] == name])
        for name in sorted({str(r["parameter"]) for r in rows})
    }


def site_summary(
    store: Store, site_code: str, since: str | None = None, until: str | None = None
) -> dict[str, Any]:
    """Exceedances and mean/max per parameter at one site."""
    site = get_site(store, site_code)
    rows = list_readings(store, str(site["code"]), since=since, until=until)
    exceedances = [str(row["code"]) for row in rows if row["exceedance"]]
    return {
        "site_code": site["code"],
        "plant_code": site["plant_code"],
        "position": site["position"],
        "readings": len(rows),
        "exceedances": len(exceedances),
        "exceedance_codes": exceedances,
        "exceedance_pct": ranking.pct(len(exceedances), len(rows)),
        "parameters": _by_parameter(rows),
        "partial": not rows,
    }


def impact(
    store: Store,
    plant_code: str,
    parameter: str,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Paired upstream/downstream means; deterioration is a downstream
    rise (fall for dissolved oxygen, half-unit shift for pH)."""
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    plant = plants.get_plant(store, plant_code)
    sides: dict[str, list[dict[str, Any]]] = {"upstream": [], "downstream": []}
    for site in list_sites(store, str(plant["code"])):
        position = str(site["position"])
        if position in sides:
            sides[position].extend(list_readings(store, str(site["code"]), parameter, since, until))
    upstream = ranking.mean(ranking.field_values(sides["upstream"], "value"), 3)
    downstream = ranking.mean(ranking.field_values(sides["downstream"], "value"), 3)
    delta = (
        round(downstream - upstream, 3) if upstream is not None and downstream is not None else None
    )
    deterioration = delta is not None and (
        delta < 0
        if parameter == "dissolved_oxygen"
        else abs(delta) >= 0.5
        if parameter == "ph"
        else delta > 0
    )
    return {
        "plant_code": plant["code"],
        "parameter": parameter,
        "unit": specs.PARAMETER_UNITS[parameter][0],
        "upstream_readings": len(sides["upstream"]),
        "downstream_readings": len(sides["downstream"]),
        "upstream_mean": upstream,
        "downstream_mean": downstream,
        "delta": delta,
        "delta_pct": ranking.pct(delta, upstream)
        if delta is not None and upstream is not None
        else None,
        "deterioration": deterioration,
        "partial": upstream is None or downstream is None,
    }


def trend(store: Store, site_code: str, parameter: str | None = None) -> dict[str, Any]:
    """Monthly readings, exceedances and per-parameter means."""
    site = get_site(store, site_code)
    rows = list_readings(store, str(site["code"]), parameter)
    entries = []
    for month, month_rows in ranking.monthly_groups(rows, "sampled_at"):
        entries.append(
            {
                "month": month,
                "readings": len(month_rows),
                "exceedances": sum(1 for r in month_rows if r["exceedance"]),
                "parameters": _by_parameter(month_rows),
            }
        )
    return {"site_code": site["code"], "months": entries, "partial": not entries}


def compare_sites(
    store: Store,
    parameter: str,
    plant_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    """Rank sites by exceedance rate for one parameter, best first."""
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    summaries = []
    for site in list_sites(store, plant_code):
        rows = list_readings(store, str(site["code"]), parameter, since, until)
        summaries.append(
            {
                "site_code": site["code"],
                "plant_code": site["plant_code"],
                "position": site["position"],
                "partial": not rows,
                **_parameter_stats(rows),
            }
        )
    ranked = sorted(
        summaries,
        key=lambda s: (
            s["exceedance_pct"] is None,
            s["exceedance_pct"] or 0.0,
            s["exceedances"],
            s["site_code"],
        ),
    )
    measured = bool(ranked) and not ranked[0]["partial"]
    return {
        "parameter": parameter,
        "sites": ranked,
        "best_site": ranked[0]["site_code"] if measured else None,
        "partial": not ranked or any(site["partial"] for site in ranked),
    }
