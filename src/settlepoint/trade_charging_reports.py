"""Trade-effluent charging reports: comparisons, trend, watchlists.

Every figure here is derived from persisted charges, discharge
records and adjustment notes; nothing is re-estimated silently.
Prospective pricing lives in ``trade_charging_forecast`` and
arrears ageing with customer statements in
``trade_charging_arrears``. Partial answers (consents with no
charge in period, draft charges) are flagged, never hidden.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from settlepoint import ranking, specs
from settlepoint.store import Store
from settlepoint.trade import get_consent

Row = dict[str, Any]

# Applied adjustment notes netted per charge; joined wherever an
# effective (post-adjustment) figure is reported.
_APPLIED_NET_JOIN = (
    " LEFT JOIN (SELECT charge_code,"
    " SUM(CASE WHEN kind = 'debit' THEN amount_cents ELSE -amount_cents END)"
    " AS net_cents FROM charge_adjustments WHERE status = 'applied'"
    " GROUP BY charge_code) adj ON adj.charge_code = ch.code"
)


def tariff_compare(store: Store, period_start: str, period_end: str) -> Row:
    """Effective rate per cubic metre by consent over a period.

    Persisted non-void charges are the evidence; active consents
    with no charge in the period are counted and make the answer
    partial rather than quietly dropping out of the league.
    """
    start, end = specs.require_date_range(period_start, period_end)
    rows = store.query_all(
        "SELECT ch.consent_code, c.customer_code, c.plant_code,"
        " COUNT(*) AS charges, SUM(ch.volume_m3) AS volume_m3,"
        " SUM(ch.total_cents) AS total_cents, SUM(ch.surcharge_cents) AS surcharge_cents,"
        " COALESCE(SUM(adj.net_cents), 0) AS adjustment_cents"
        " FROM consent_charges ch JOIN trade_consents c ON c.code = ch.consent_code"
        + _APPLIED_NET_JOIN
        + " WHERE ch.status != 'void' AND ch.period_start >= ? AND ch.period_end <= ?"
        " GROUP BY ch.consent_code ORDER BY ch.consent_code",
        (start, end),
    )
    missing = store.query_one_required(
        "SELECT COUNT(*) AS n FROM trade_consents c WHERE c.status = 'active'"
        " AND NOT EXISTS (SELECT 1 FROM consent_charges ch"
        "   WHERE ch.consent_code = c.code AND ch.status != 'void'"
        "     AND ch.period_start >= ? AND ch.period_end <= ?)",
        (start, end),
    )
    total_cents = sum(int(row["total_cents"]) for row in rows)
    for row in rows:
        effective = int(row["total_cents"]) + int(row["adjustment_cents"])
        row["effective_cents"] = effective
        row["volume_m3"] = round(float(row["volume_m3"]), 3)
        row["cents_per_m3"] = (
            round(effective / float(row["volume_m3"]), 2) if row["volume_m3"] else None
        )
        row["share_pct"] = ranking.pct(int(row["total_cents"]), total_cents, 2)
    ranked = sorted(
        rows,
        key=lambda row: (
            row["cents_per_m3"] is None,
            -(row["cents_per_m3"] or 0),
            str(row["consent_code"]),
        ),
    )
    for position, row in enumerate(ranked, start=1):
        row["rank"] = position
    return {
        "period_start": start,
        "period_end": end,
        "consents": ranked,
        "charged_consents": len(ranked),
        "active_consents_without_charge": int(missing["n"]),
        "total_cents": total_cents,
        "partial": int(missing["n"]) > 0 or not ranked,
    }


def charging_trend(store: Store, consent_code: str) -> Row:
    """Monthly charged totals for one consent, adjustments included."""
    consent_row = get_consent(store, consent_code)
    months = store.query_all(
        "SELECT substr(ch.period_start, 1, 7) AS month, COUNT(*) AS charges,"
        " SUM(ch.volume_m3) AS volume_m3, SUM(ch.bod_kg) AS bod_kg,"
        " SUM(ch.ss_kg) AS ss_kg, SUM(ch.surcharge_cents) AS surcharge_cents,"
        " SUM(ch.total_cents) AS total_cents,"
        " COALESCE(SUM(adj.net_cents), 0) AS adjustment_cents"
        " FROM consent_charges ch"
        + _APPLIED_NET_JOIN
        + " WHERE ch.consent_code = ? AND ch.status != 'void'"
        " GROUP BY month ORDER BY month",
        (consent_code,),
    )
    previous: int | None = None
    for month in months:
        effective = int(month["total_cents"]) + int(month["adjustment_cents"])
        month["effective_cents"] = effective
        month["volume_m3"] = round(float(month["volume_m3"]), 3)
        month["change_pct"] = (
            None if previous is None else ranking.pct(effective - previous, previous, 2)
        )
        previous = effective
    return {
        "consent_code": consent_code,
        "customer_code": consent_row["customer_code"],
        "months": months,
        "total_cents": sum(int(month["total_cents"]) for month in months),
        "effective_cents": sum(int(month["effective_cents"]) for month in months),
        "partial": len(months) < 2,
    }


COMPARE_GROUPINGS = ("plant", "customer")


def charging_compare(
    store: Store, period_start: str, period_end: str, compare_by: str = "plant"
) -> Row:
    """Charged totals grouped by plant or by customer, ranked."""
    grouping = specs.require_choice(compare_by, COMPARE_GROUPINGS, "by")
    start, end = specs.require_date_range(period_start, period_end)
    # Closed literal chosen by the validated grouping, never caller text.
    column = "c.plant_code" if grouping == "plant" else "c.customer_code"
    rows = store.query_all(
        f"SELECT {column} AS group_code, COUNT(DISTINCT ch.consent_code) AS consents,"
        " COUNT(*) AS charges, SUM(ch.volume_m3) AS volume_m3,"
        " SUM(ch.surcharge_cents) AS surcharge_cents,"
        " SUM(ch.total_cents) AS total_cents,"
        " COALESCE(SUM(adj.net_cents), 0) AS adjustment_cents"
        " FROM consent_charges ch JOIN trade_consents c ON c.code = ch.consent_code"
        + _APPLIED_NET_JOIN
        + " WHERE ch.status != 'void' AND ch.period_start >= ? AND ch.period_end <= ?"
        f" GROUP BY {column} ORDER BY total_cents DESC, group_code",
        (start, end),
    )
    total = sum(int(row["total_cents"]) for row in rows)
    for position, row in enumerate(rows, start=1):
        row["rank"] = position
        row["effective_cents"] = int(row["total_cents"]) + int(row["adjustment_cents"])
        row["volume_m3"] = round(float(row["volume_m3"]), 3)
        row["share_pct"] = ranking.pct(int(row["total_cents"]), total, 2)
    return {
        "by": grouping,
        "period_start": start,
        "period_end": end,
        "groups": rows,
        "total_cents": total,
        "partial": not rows,
    }


def charging_watchlist(
    store: Store,
    plant_code: str | None = None,
    watchlist_as_of: str | None = None,
    stale_days: int = 90,
) -> Row:
    """Active consents whose charging evidence needs attention.

    Reasons: no tariff, strength results stale or absent, planned
    campaign samples missing after the campaign period, repeated
    exceedance surcharges in the last year, draft charges left
    uninvoiced. A consent with no reasons is not listed.
    """
    plant = specs.optional_code(plant_code, "plant")
    as_of = specs.as_of_day(watchlist_as_of)
    stale = specs.require_whole(stale_days, "stale_days", 1, 730)
    stale_before = (as_of - timedelta(days=stale)).isoformat()
    year_before = (as_of - timedelta(days=365)).isoformat()
    rows = store.query_all(
        "SELECT c.code AS consent_code, c.customer_code, c.plant_code,"
        " EXISTS (SELECT 1 FROM consent_tariffs t WHERE t.consent_code = c.code)"
        "   AS has_tariff,"
        " (SELECT MAX(discharge_date) FROM consent_results r"
        "   WHERE r.consent_code = c.code AND r.parameter IN ('bod5', 'tss'))"
        "   AS latest_strength_on,"
        " (SELECT COUNT(*) FROM consent_charges ch WHERE ch.consent_code = c.code"
        "   AND ch.surcharge_cents > 0 AND ch.status != 'void'"
        "   AND ch.period_start >= ?) AS surcharge_charges,"
        " (SELECT COUNT(*) FROM consent_charges ch WHERE ch.consent_code = c.code"
        "   AND ch.status = 'draft') AS draft_charges,"
        " COALESCE((SELECT SUM(camp.planned_samples - COALESCE(taken.n, 0))"
        "   FROM charge_sampling_campaigns camp"
        "   LEFT JOIN (SELECT campaign_code, COUNT(*) AS n"
        "              FROM charge_strength_samples"
        "              WHERE status = 'taken' GROUP BY campaign_code) taken"
        "     ON taken.campaign_code = camp.code"
        "   WHERE camp.consent_code = c.code AND camp.period_end < ?"
        "     AND camp.status IN ('planned', 'active')"
        "     AND COALESCE(taken.n, 0) < camp.planned_samples), 0) AS missing_samples"
        " FROM trade_consents c WHERE c.status = 'active'"
        "   AND (? IS NULL OR c.plant_code = ?) ORDER BY c.code",
        (year_before, as_of.isoformat(), plant, plant),
    )
    flagged: list[Row] = []
    for row in rows:
        reasons: list[str] = []
        if not row["has_tariff"]:
            reasons.append("no_tariff")
        latest = row["latest_strength_on"]
        if latest is None:
            reasons.append("no_strength_results")
        elif str(latest) < stale_before:
            reasons.append("stale_strength")
        if int(row["missing_samples"]) > 0:
            reasons.append("missing_campaign_samples")
        if int(row["surcharge_charges"]) >= 2:
            reasons.append("repeated_surcharges")
        if int(row["draft_charges"]) > 0:
            reasons.append("draft_charges")
        if reasons:
            flagged.append({**row, "reasons": reasons})
    return {
        "plant_code": plant,
        "as_of": as_of.isoformat(),
        "stale_days": stale,
        "active_consents": len(rows),
        "flagged": flagged,
        "flagged_consents": len(flagged),
        "partial": bool(flagged),
    }
