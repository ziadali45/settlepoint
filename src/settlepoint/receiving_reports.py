"""Receiving-water reporting: site summaries, impact, trend, ranking.

Sites, limits and readings live in ``receiving``; every figure
here is derived from the recorded readings and the limit in
force on the sampled day, so reporting never restates a verdict.
"""

from __future__ import annotations

from typing import Any

from settlepoint import ranking, specs
from settlepoint.receiving import (
    _by_parameter,
    _parameter_stats,
    get_site,
    list_readings,
    list_sites,
)
from settlepoint.store import Store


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
