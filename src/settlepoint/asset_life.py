"""Asset remaining life, depreciation and replacement forecasting.

Depreciation is straight-line from purchase cost to residual value
over the useful life, counted from the installation date. An asset
with no financials recorded reports that plainly instead of inventing
a book value; the replacement forecast only includes assets whose
end-of-life year can actually be derived.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from settlepoint import specs
from settlepoint.assets import get_asset
from settlepoint.errors import invalid
from settlepoint.plants import get_plant
from settlepoint.store import Store, require_actor


def _check_cents(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid(field, "must be a whole number of cents")
    if value < 0:
        raise invalid(field, "must not be negative")
    return value


def set_asset_financials(
    store: Store,
    actor: str | None,
    code: str,
    purchase_cost_cents: int,
    useful_life_years: float,
    residual_value_cents: int = 0,
    replacement_cost_cents: int = 0,
) -> dict[str, Any]:
    actor = require_actor(actor)
    purchase = _check_cents(purchase_cost_cents, "purchase_cost_cents")
    residual = _check_cents(residual_value_cents, "residual_value_cents")
    replacement = _check_cents(replacement_cost_cents, "replacement_cost_cents")
    life = specs.require_positive(useful_life_years, "useful_life_years")
    if life > 100:
        raise invalid("useful_life_years", "must not exceed 100 years")
    if residual > purchase:
        raise invalid("residual_value_cents", "must not exceed purchase cost")
    with store.transaction():
        asset = get_asset(store, code)
        if not asset["installed_on"]:
            raise invalid("installed_on", "depreciation needs an installation date")
        store.execute(
            "UPDATE assets SET purchase_cost_cents = ?, residual_value_cents = ?,"
            " useful_life_years = ?, replacement_cost_cents = ? WHERE code = ?",
            (purchase, residual, life, replacement, asset["code"]),
        )
        store.audit(
            actor,
            "financials",
            "asset",
            str(asset["code"]),
            f"purchase_cents={purchase} life_years={life}",
        )
    return asset_depreciation(store, code)


def _end_of_life(installed: date, life_years: float) -> date:
    return installed + timedelta(days=round(life_years * 365.25))


def asset_depreciation(store: Store, code: str, as_of: str | None = None) -> dict[str, Any]:
    asset = get_asset(store, code)
    day = specs.parse_date(as_of, "as_of") if as_of else specs.now_utc().date()
    result: dict[str, Any] = {
        "asset_code": asset["code"],
        "plant_code": asset["plant_code"],
        "status": asset["status"],
        "installed_on": asset["installed_on"],
        "as_of": day.isoformat(),
        "purchase_cost_cents": int(asset["purchase_cost_cents"]),
        "residual_value_cents": int(asset["residual_value_cents"]),
        "replacement_cost_cents": int(asset["replacement_cost_cents"]),
        "useful_life_years": asset["useful_life_years"],
    }
    if not asset["installed_on"] or not asset["useful_life_years"]:
        result.update(
            {
                "financials_recorded": False,
                "age_years": None,
                "remaining_life_years": None,
                "end_of_life_on": None,
                "book_value_cents": None,
                "annual_depreciation_cents": None,
                "past_end_of_life": False,
            }
        )
        return result
    installed = specs.parse_date(str(asset["installed_on"]), "installed_on")
    if day < installed:
        raise invalid("as_of", "must not precede installed_on")
    life = float(asset["useful_life_years"])
    age_years = (day - installed).days / 365.25
    depreciable = int(asset["purchase_cost_cents"]) - int(asset["residual_value_cents"])
    annual = depreciable / life
    accumulated = min(depreciable, round(annual * age_years))
    result.update(
        {
            "financials_recorded": True,
            "age_years": round(age_years, 2),
            "remaining_life_years": round(max(0.0, life - age_years), 2),
            "end_of_life_on": _end_of_life(installed, life).isoformat(),
            "book_value_cents": int(asset["purchase_cost_cents"]) - accumulated,
            "annual_depreciation_cents": round(annual),
            "past_end_of_life": age_years >= life,
        }
    )
    return result


def replacement_forecast(
    store: Store, plant_code: str | None = None, horizon_years: int = 10, as_of: str | None = None
) -> dict[str, Any]:
    """Replacement cost falling due per year over the horizon.

    Assets already past end of life are reported separately as overdue
    rather than folded into the first forecast year, and assets with
    no financials are counted as unknown, not as free.
    """
    if horizon_years < 1 or horizon_years > 50:
        raise invalid("horizon_years", "must be between 1 and 50")
    plant = get_plant(store, plant_code) if plant_code else None
    day = specs.parse_date(as_of, "as_of") if as_of else specs.now_utc().date()
    rows = store.query_all(
        "SELECT code, plant_code, status, installed_on, useful_life_years,"
        " replacement_cost_cents, purchase_cost_cents, residual_value_cents"
        " FROM assets WHERE status != 'retired'"
        "   AND (? IS NULL OR plant_code = ?) ORDER BY code",
        (plant["code"] if plant else None, plant["code"] if plant else None),
    )
    by_year: dict[int, dict[str, Any]] = {}
    overdue: list[dict[str, Any]] = []
    unknown = 0
    for row in rows:
        if not row["installed_on"] or not row["useful_life_years"]:
            unknown += 1
            continue
        installed = specs.parse_date(str(row["installed_on"]), "installed_on")
        end = _end_of_life(installed, float(row["useful_life_years"]))
        entry = {
            "asset_code": row["code"],
            "plant_code": row["plant_code"],
            "end_of_life_on": end.isoformat(),
            "replacement_cost_cents": int(row["replacement_cost_cents"]),
        }
        if end <= day:
            overdue.append(entry)
        elif end.year <= day.year + horizon_years:
            bucket = by_year.setdefault(
                end.year, {"year": end.year, "assets": 0, "replacement_cost_cents": 0}
            )
            bucket["assets"] += 1
            bucket["replacement_cost_cents"] += int(row["replacement_cost_cents"])
    years = [by_year[year] for year in sorted(by_year)]
    return {
        "plant_code": plant["code"] if plant else None,
        "as_of": day.isoformat(),
        "horizon_years": horizon_years,
        "by_year": years,
        "forecast_total_cents": sum(int(y["replacement_cost_cents"]) for y in years),
        "overdue": overdue,
        "overdue_count": len(overdue),
        "overdue_cost_cents": sum(int(e["replacement_cost_cents"]) for e in overdue),
        "unknown_financials": unknown,
    }
