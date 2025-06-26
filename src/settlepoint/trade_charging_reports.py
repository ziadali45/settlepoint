"""Trade-effluent charging reports: forecasts, comparisons, watchlists.

Every figure here is derived from persisted charges, discharge
records and adjustment notes; nothing is re-estimated silently.
Forecasts state their basis window and scale the variable
element only, because the fixed element does not grow with the
horizon. Partial answers (assumed strength, missing samples,
consents with no charge in period) are flagged, never hidden.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import charging, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store

Row = dict[str, Any]


def _round_cents(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def forecast_charge(
    store: Store,
    consent_code: str,
    forecast_days: int = 30,
    basis_days: int = 90,
    forecast_as_of: str | None = None,
) -> Row:
    """Project the next period's charge from recent strength/volume.

    The basis window is priced exactly as a charge would be, then
    its variable and surcharge elements are scaled by
    forecast discharge days over basis discharge days. The fixed
    element is charged once. Assumed strength in the basis makes
    the forecast partial, and it says so.
    """
    days = specs.require_whole(forecast_days, "forecast_days", 1, 366)
    basis = specs.require_whole(basis_days, "basis_days", 7, 730)
    end = specs.as_of_day(forecast_as_of)
    start = end - timedelta(days=basis - 1)
    estimate = charging.estimate_charge(store, consent_code, start.isoformat(), end.isoformat())
    discharge_days = int(estimate["discharge_days"])
    scale = Decimal(days) / Decimal(discharge_days) if discharge_days else Decimal(0)
    variable = _round_cents(Decimal(int(estimate["variable_cents"])) * scale)
    surcharge = _round_cents(Decimal(int(estimate["surcharge_cents"])) * scale)
    fixed = int(estimate["fixed_cents"])
    total = fixed + variable + surcharge
    return {
        "consent_code": estimate["consent_code"],
        "customer_code": estimate["customer_code"],
        "basis_start": start.isoformat(),
        "basis_end": end.isoformat(),
        "basis_days": basis,
        "basis_discharge_days": discharge_days,
        "basis_volume_m3": estimate["volume_m3"],
        "basis_bod_mg_l": estimate["bod_mg_l"],
        "basis_ss_mg_l": estimate["ss_mg_l"],
        "basis_bod_assumed": estimate["bod_assumed"],
        "basis_ss_assumed": estimate["ss_assumed"],
        "forecast_days": days,
        "projected_volume_m3": round(float(estimate["volume_m3"]) * float(scale), 3),
        "fixed_cents": fixed,
        "variable_cents": variable,
        "surcharge_cents": surcharge,
        "projected_cents": total,
        "projected": specs.format_money(total),
        "partial": bool(estimate["partial"]),
    }


def tariff_what_if(
    store: Store,
    consent_code: str,
    period_start: str,
    period_end: str,
    *,
    alt_fixed_cents: int = 0,
    alt_reception_cents_per_m3: int = 0,
    alt_volume_cents_per_m3: int = 0,
    alt_bod_cents_per_kg: int = 0,
    alt_ss_cents_per_kg: int = 0,
    alt_exceedance_surcharge_pct: float = 0.0,
) -> Row:
    """Re-price one period under an alternative tariff, side by side."""
    rates = {
        "alt_fixed_cents": alt_fixed_cents,
        "alt_reception_cents_per_m3": alt_reception_cents_per_m3,
        "alt_volume_cents_per_m3": alt_volume_cents_per_m3,
        "alt_bod_cents_per_kg": alt_bod_cents_per_kg,
        "alt_ss_cents_per_kg": alt_ss_cents_per_kg,
    }
    for field, value in rates.items():
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise invalid(field, "must be a whole number of cents, not negative")
    if all(value == 0 for value in rates.values()):
        raise invalid("tariff", "at least one alternative element must be positive")
    surcharge_pct = specs.require_non_negative(
        alt_exceedance_surcharge_pct, "alt_exceedance_surcharge_pct"
    )
    if surcharge_pct > 1000:
        raise invalid("alt_exceedance_surcharge_pct", "must not exceed 1000")
    current = charging.estimate_charge(store, consent_code, period_start, period_end)
    volume_cents = _round_cents(
        Decimal(str(current["volume_m3"]))
        * Decimal(alt_reception_cents_per_m3 + alt_volume_cents_per_m3)
    )
    bod_cents = _round_cents(Decimal(str(current["bod_kg"])) * Decimal(alt_bod_cents_per_kg))
    ss_cents = _round_cents(Decimal(str(current["ss_kg"])) * Decimal(alt_ss_cents_per_kg))
    variable = volume_cents + bod_cents + ss_cents
    surcharge = (
        _round_cents(Decimal(variable) * Decimal(str(surcharge_pct)) / 100)
        if int(current["exceedance_days"])
        else 0
    )
    alt_total = alt_fixed_cents + variable + surcharge
    delta = alt_total - int(current["total_cents"])
    return {
        "consent_code": current["consent_code"],
        "customer_code": current["customer_code"],
        "period_start": current["period_start"],
        "period_end": current["period_end"],
        "volume_m3": current["volume_m3"],
        "bod_kg": current["bod_kg"],
        "ss_kg": current["ss_kg"],
        "exceedance_days": current["exceedance_days"],
        "current_cents": current["total_cents"],
        "alternative_cents": alt_total,
        "alternative": specs.format_money(alt_total),
        "delta_cents": delta,
        "delta_pct": ranking.pct(delta, int(current["total_cents"]), 2),
        "cheaper_under_alternative": delta < 0,
        "partial": bool(current["partial"]),
    }
