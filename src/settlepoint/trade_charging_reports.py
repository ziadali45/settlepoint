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

from settlepoint import billing, charging, ranking, specs
from settlepoint.errors import invalid
from settlepoint.store import Store
from settlepoint.trade import get_consent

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
        " LEFT JOIN (SELECT charge_code,"
        "   SUM(CASE WHEN kind = 'debit' THEN amount_cents ELSE -amount_cents END)"
        "     AS net_cents FROM charge_adjustments WHERE status = 'applied'"
        "   GROUP BY charge_code) adj ON adj.charge_code = ch.code"
        " WHERE ch.status != 'void' AND ch.period_start >= ? AND ch.period_end <= ?"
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


_ARREARS_BUCKETS = ("current", "days_1_30", "days_31_60", "days_61_90", "days_over_90")


def _arrears_bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "days_1_30"
    if days_overdue <= 60:
        return "days_31_60"
    if days_overdue <= 90:
        return "days_61_90"
    return "days_over_90"


def arrears_ageing(
    store: Store, customer_code: str | None = None, arrears_as_of: str | None = None
) -> Row:
    """Unpaid trade-charge invoices aged by customer.

    Only invoiced charges count, at invoice total less payments
    recorded against that invoice; applied adjustment notes are
    shown alongside because they change what should be chased
    even though the issued invoice does not move.
    """
    customer = specs.optional_code(customer_code, "customer")
    as_of = specs.as_of_day(arrears_as_of)
    rows = store.query_all(
        "SELECT c.customer_code, ch.code AS charge_code, ch.consent_code,"
        " i.code AS invoice_code, i.status AS invoice_status,"
        " COALESCE(i.due_on, i.period_end) AS due_on,"
        " i.total_cents, i.paid_cents,"
        " CAST(julianday(?) - julianday(COALESCE(i.due_on, i.period_end))"
        "   AS INTEGER) AS days_overdue,"
        " COALESCE(adj.net_cents, 0) AS adjustment_cents"
        " FROM consent_charges ch"
        " JOIN trade_consents c ON c.code = ch.consent_code"
        " JOIN invoices i ON i.code = ch.invoice_code"
        " LEFT JOIN (SELECT charge_code,"
        "   SUM(CASE WHEN kind = 'debit' THEN amount_cents ELSE -amount_cents END)"
        "     AS net_cents FROM charge_adjustments WHERE status = 'applied'"
        "   GROUP BY charge_code) adj ON adj.charge_code = ch.code"
        " WHERE ch.status = 'invoiced' AND i.status != 'void'"
        "   AND i.total_cents > i.paid_cents"
        "   AND (? IS NULL OR c.customer_code = ?)"
        " ORDER BY c.customer_code, due_on, ch.code",
        (as_of.isoformat(), customer, customer),
    )
    customers: dict[str, Row] = {}
    for row in rows:
        row["outstanding_cents"] = int(row["total_cents"]) - int(row["paid_cents"])
        row["bucket"] = _arrears_bucket(int(row["days_overdue"]))
        entry = customers.setdefault(
            str(row["customer_code"]),
            {
                "customer_code": row["customer_code"],
                "invoices": 0,
                "outstanding_cents": 0,
                "adjustment_cents": 0,
                **dict.fromkeys(_ARREARS_BUCKETS, 0),
            },
        )
        entry["invoices"] += 1
        entry["outstanding_cents"] += row["outstanding_cents"]
        entry["adjustment_cents"] += int(row["adjustment_cents"])
        entry[row["bucket"]] += row["outstanding_cents"]
    overdue = sum(int(row["outstanding_cents"]) for row in rows if row["days_overdue"] > 0)
    return {
        "customer_code": customer,
        "as_of": as_of.isoformat(),
        "customers": sorted(customers.values(), key=lambda e: str(e["customer_code"])),
        "invoices": rows,
        "outstanding_cents": sum(int(row["outstanding_cents"]) for row in rows),
        "overdue_cents": overdue,
        "partial": overdue > 0,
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
        " LEFT JOIN (SELECT charge_code,"
        "   SUM(CASE WHEN kind = 'debit' THEN amount_cents ELSE -amount_cents END)"
        "     AS net_cents FROM charge_adjustments WHERE status = 'applied'"
        "   GROUP BY charge_code) adj ON adj.charge_code = ch.code"
        " WHERE ch.consent_code = ? AND ch.status != 'void'"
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
        " LEFT JOIN (SELECT charge_code,"
        "   SUM(CASE WHEN kind = 'debit' THEN amount_cents ELSE -amount_cents END)"
        "     AS net_cents FROM charge_adjustments WHERE status = 'applied'"
        "   GROUP BY charge_code) adj ON adj.charge_code = ch.code"
        " WHERE ch.status != 'void' AND ch.period_start >= ? AND ch.period_end <= ?"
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


def customer_statement(store: Store, customer_code: str) -> Row:
    """Every live trade charge for a customer, effective and owed."""
    customer = billing.get_customer(store, customer_code)
    rows = store.query_all(
        "SELECT ch.*, c.plant_code, i.status AS invoice_status,"
        " i.total_cents AS invoice_total_cents, i.paid_cents,"
        " COALESCE(adj.net_cents, 0) AS adjustment_cents"
        " FROM consent_charges ch JOIN trade_consents c ON c.code = ch.consent_code"
        " LEFT JOIN invoices i ON i.code = ch.invoice_code"
        " LEFT JOIN (SELECT charge_code,"
        "   SUM(CASE WHEN kind = 'debit' THEN amount_cents ELSE -amount_cents END)"
        "     AS net_cents FROM charge_adjustments WHERE status = 'applied'"
        "   GROUP BY charge_code) adj ON adj.charge_code = ch.code"
        " WHERE c.customer_code = ? AND ch.status != 'void'"
        " ORDER BY ch.period_start, ch.code",
        (customer["code"],),
    )
    for row in rows:
        row["effective_cents"] = int(row["total_cents"]) + int(row["adjustment_cents"])
        row["outstanding_cents"] = (
            int(row["invoice_total_cents"]) - int(row["paid_cents"]) if row["invoice_code"] else 0
        )
    return {
        "customer_code": customer["code"],
        "charges": rows,
        "charge_count": len(rows),
        "charged_cents": sum(int(row["total_cents"]) for row in rows),
        "effective_cents": sum(int(row["effective_cents"]) for row in rows),
        "outstanding_cents": sum(int(row["outstanding_cents"]) for row in rows),
        "partial": any(row["status"] == "draft" for row in rows),
    }
