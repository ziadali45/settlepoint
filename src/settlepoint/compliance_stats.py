"""Permit compliance statistics: percentiles and rolling means.

Many permits are written as percentile standards (for example 95% of
samples below a limit) or rolling-average standards, not as absolute
maxima. Judging those with a simple max misstates compliance in both
directions. This module evaluates effluent results against the
permit limit three ways: absolute exceedances, the empirical
percentile of the sample set, and rolling means over a window, so
the operator can see which standard is actually binding.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.compliance import get_permit
from settlepoint.errors import invalid
from settlepoint.spc_stats import percentile
from settlepoint.store import Store


def _effluent_series(
    store: Store, plant_code: str, parameter: str, since: str | None, until: str | None
) -> list[dict[str, Any]]:
    return store.query_all(
        "SELECT date(s.sampled_at) AS sampled_on, r.value"
        " FROM samples s JOIN lab_results r ON r.sample_code = s.code"
        " WHERE s.plant_code = ? AND s.point = 'effluent' AND r.parameter = ?"
        " AND (? IS NULL OR date(s.sampled_at) >= ?)"
        " AND (? IS NULL OR date(s.sampled_at) <= ?)"
        " ORDER BY s.sampled_at, s.code",
        (plant_code, parameter, *specs.optional_date_range(since, until)),
    )


def rolling_means(values: list[float], window: int) -> list[float]:
    """Mean of each trailing window; empty when data is too short."""
    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise invalid("window", "must be a positive whole number")
    if len(values) < window:
        return []
    return [
        round(sum(values[index - window + 1 : index + 1]) / window, 6)
        for index in range(window - 1, len(values))
    ]


def compliance_statistics(
    store: Store,
    permit_code: str,
    parameter: str,
    *,
    percentile_standard: float = 95.0,
    rolling_window: int = 7,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    permit = get_permit(store, permit_code)
    parameter = specs.require_choice(parameter, specs.PARAMETERS, "parameter")
    if not 50.0 < percentile_standard < 100.0:
        raise invalid("percentile_standard", "must be between 50 and 100")
    limits = store.query_all(
        "SELECT averaging, limit_value, unit FROM permit_limits"
        " WHERE permit_code = ? AND parameter = ? ORDER BY averaging",
        (permit["code"], parameter),
    )
    series = _effluent_series(store, str(permit["plant_code"]), parameter, since, until)
    values = [float(row["value"]) for row in series]
    daily_limit = next(
        (float(row["limit_value"]) for row in limits if row["averaging"] == "daily"), None
    )
    reference_limit = daily_limit
    if reference_limit is None and limits:
        reference_limit = float(limits[0]["limit_value"])
    exceedances = (
        [row for row in series if float(row["value"]) > reference_limit]
        if reference_limit is not None
        else []
    )
    empirical = percentile(values, percentile_standard) if values else None
    means = rolling_means(values, rolling_window)
    rolling_breaches = (
        sum(1 for mean in means if mean > reference_limit) if reference_limit is not None else 0
    )
    return {
        "permit_code": permit["code"],
        "plant_code": permit["plant_code"],
        "parameter": parameter,
        "limits": limits,
        "reference_limit": reference_limit,
        "samples": len(values),
        "mean": round(sum(values) / len(values), 6) if values else None,
        "maximum": max(values) if values else None,
        "absolute_exceedances": len(exceedances),
        "exceedance_dates": [row["sampled_on"] for row in exceedances],
        "compliance_rate_pct": round(100.0 * (len(values) - len(exceedances)) / len(values), 2)
        if values
        else None,
        "percentile_standard": percentile_standard,
        "empirical_percentile": round(empirical, 6) if empirical is not None else None,
        "percentile_compliant": (
            empirical <= reference_limit
            if empirical is not None and reference_limit is not None
            else None
        ),
        "rolling_window": rolling_window,
        "rolling_means": means,
        "rolling_breaches": rolling_breaches,
        "partial": not values or reference_limit is None,
    }
