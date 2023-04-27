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
