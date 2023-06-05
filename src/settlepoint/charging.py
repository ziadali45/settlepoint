"""Trade-effluent charging: strength-based bills for consented discharges.

The charge follows the Mogden structure used by sewerage undertakers:
a fixed element plus volume priced for reception and treatment, plus
the biological and solids load actually discharged. Load is estimated
from sampled BOD5/TSS concentrations applied to metered volume; when
no sample exists for a parameter the tariff's reference strength is
used and the estimate says so, rather than silently assuming clean
effluent. Flow-limit exceedance days attract the tariff surcharge on
the variable element.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from settlepoint import billing, specs
from settlepoint.errors import duplicate, invalid, not_found
from settlepoint.store import Store, require_actor
from settlepoint.trade import get_consent


def _check_cents(value: int, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise invalid(field, "must be a whole number of cents")
    if value < 0:
        raise invalid(field, "must not be negative")
    return value


def set_tariff(
    store: Store,
    actor: str | None,
    consent_code: str,
    *,
    fixed_cents: int = 0,
    reception_cents_per_m3: int = 0,
    volume_cents_per_m3: int = 0,
    bod_cents_per_kg: int = 0,
    ss_cents_per_kg: int = 0,
    reference_bod_mg_l: float = 300.0,
    reference_ss_mg_l: float = 400.0,
    exceedance_surcharge_pct: float = 0.0,
) -> dict[str, Any]:
    """Create or replace the charging tariff for one consent."""
    actor = require_actor(actor)
    amounts = {
        "fixed_cents": _check_cents(fixed_cents, "fixed_cents"),
        "reception_cents_per_m3": _check_cents(reception_cents_per_m3, "reception_cents_per_m3"),
        "volume_cents_per_m3": _check_cents(volume_cents_per_m3, "volume_cents_per_m3"),
        "bod_cents_per_kg": _check_cents(bod_cents_per_kg, "bod_cents_per_kg"),
        "ss_cents_per_kg": _check_cents(ss_cents_per_kg, "ss_cents_per_kg"),
    }
    if all(amount == 0 for amount in amounts.values()):
        raise invalid("tariff", "at least one charge element must be positive")
    reference_bod = specs.require_positive(reference_bod_mg_l, "reference_bod_mg_l")
    reference_ss = specs.require_positive(reference_ss_mg_l, "reference_ss_mg_l")
    surcharge = specs.require_non_negative(exceedance_surcharge_pct, "exceedance_surcharge_pct")
    if surcharge > 1000:
        raise invalid("exceedance_surcharge_pct", "must not exceed 1000")
    with store.transaction():
        consent = get_consent(store, consent_code)
        now = specs.format_datetime(specs.now_utc())
        store.execute(
            "INSERT INTO consent_tariffs (consent_code, fixed_cents, reception_cents_per_m3,"
            " volume_cents_per_m3, bod_cents_per_kg, ss_cents_per_kg, reference_bod_mg_l,"
            " reference_ss_mg_l, exceedance_surcharge_pct, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (consent_code) DO UPDATE SET"
            " fixed_cents = excluded.fixed_cents,"
            " reception_cents_per_m3 = excluded.reception_cents_per_m3,"
            " volume_cents_per_m3 = excluded.volume_cents_per_m3,"
            " bod_cents_per_kg = excluded.bod_cents_per_kg,"
            " ss_cents_per_kg = excluded.ss_cents_per_kg,"
            " reference_bod_mg_l = excluded.reference_bod_mg_l,"
            " reference_ss_mg_l = excluded.reference_ss_mg_l,"
            " exceedance_surcharge_pct = excluded.exceedance_surcharge_pct,"
            " updated_at = excluded.updated_at",
            (
                consent["code"],
                amounts["fixed_cents"],
                amounts["reception_cents_per_m3"],
                amounts["volume_cents_per_m3"],
                amounts["bod_cents_per_kg"],
                amounts["ss_cents_per_kg"],
                reference_bod,
                reference_ss,
                surcharge,
                now,
                now,
            ),
        )
        store.audit(actor, "tariff_set", "trade_consent", str(consent["code"]), "charging tariff")
    return get_tariff(store, str(consent["code"]))


def get_tariff(store: Store, consent_code: str) -> dict[str, Any]:
    consent = get_consent(store, consent_code)
    row = store.query_one(
        "SELECT * FROM consent_tariffs WHERE consent_code = ?", (consent["code"],)
    )
    if row is None:
        raise not_found("consent tariff", str(consent["code"]))
    return row


def _round_cents(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def estimate_charge(
    store: Store, consent_code: str, period_start: str, period_end: str
) -> dict[str, Any]:
    """Price one period from recorded discharges and sampled strength.

    Concentrations are flow-weighted by discharge day where a result
    exists; unsampled parameters fall back to the reference strength
    and are flagged ``assumed`` so the bill can be challenged honestly.
    """
    consent = get_consent(store, consent_code)
    tariff = get_tariff(store, str(consent["code"]))
    start_iso, end_iso = specs.require_date_range(period_start, period_end)
    discharge = store.query_one_required(
        "SELECT COUNT(*) AS days, COALESCE(SUM(flow_m3), 0) AS volume_m3,"
        " SUM(CASE WHEN flow_m3 > ? THEN 1 ELSE 0 END) AS exceedance_days"
        " FROM consent_discharges WHERE consent_code = ?"
        " AND discharge_date BETWEEN ? AND ?",
        (consent["max_daily_flow_m3"], consent["code"], start_iso, end_iso),
    )
    strength = store.query_all(
        "SELECT r.parameter, COUNT(*) AS samples,"
        " SUM(r.value * d.flow_m3) AS weighted_total,"
        " SUM(d.flow_m3) AS sampled_flow_m3, AVG(r.value) AS mean_value"
        " FROM consent_results r"
        " JOIN consent_discharges d ON d.consent_code = r.consent_code"
        "   AND d.discharge_date = r.discharge_date"
        " WHERE r.consent_code = ? AND r.parameter IN ('bod5', 'tss')"
        "   AND r.discharge_date BETWEEN ? AND ?"
        " GROUP BY r.parameter",
        (consent["code"], start_iso, end_iso),
    )
    by_parameter = {str(row["parameter"]): row for row in strength}
    volume = Decimal(str(discharge["volume_m3"]))

    def concentration(parameter: str, reference: float) -> tuple[Decimal, bool, int]:
        row = by_parameter.get(parameter)
        if row is None or float(row["sampled_flow_m3"]) <= 0:
            return Decimal(str(reference)), True, 0
        weighted = Decimal(str(row["weighted_total"])) / Decimal(str(row["sampled_flow_m3"]))
        return weighted, False, int(row["samples"])

    bod_conc, bod_assumed, bod_samples = concentration("bod5", float(tariff["reference_bod_mg_l"]))
    ss_conc, ss_assumed, ss_samples = concentration("tss", float(tariff["reference_ss_mg_l"]))
    # mg/L over m3: 1 mg/L x 1 m3 = 1 g, so kg = volume x conc / 1000.
    bod_kg = volume * bod_conc / Decimal(1000)
    ss_kg = volume * ss_conc / Decimal(1000)
    volume_cents = _round_cents(
        volume * Decimal(int(tariff["reception_cents_per_m3"]) + int(tariff["volume_cents_per_m3"]))
    )
    bod_cents = _round_cents(bod_kg * Decimal(int(tariff["bod_cents_per_kg"])))
    ss_cents = _round_cents(ss_kg * Decimal(int(tariff["ss_cents_per_kg"])))
    variable = volume_cents + bod_cents + ss_cents
    exceedance_days = int(discharge["exceedance_days"] or 0)
    surcharge_cents = (
        _round_cents(Decimal(variable) * Decimal(str(tariff["exceedance_surcharge_pct"])) / 100)
        if exceedance_days
        else 0
    )
    fixed = int(tariff["fixed_cents"])
    return {
        "consent_code": consent["code"],
        "customer_code": consent["customer_code"],
        "period_start": start_iso,
        "period_end": end_iso,
        "discharge_days": int(discharge["days"]),
        "volume_m3": round(float(volume), 3),
        "bod_mg_l": round(float(bod_conc), 3),
        "bod_assumed": bod_assumed,
        "bod_samples": bod_samples,
        "bod_kg": round(float(bod_kg), 3),
        "ss_mg_l": round(float(ss_conc), 3),
        "ss_assumed": ss_assumed,
        "ss_samples": ss_samples,
        "ss_kg": round(float(ss_kg), 3),
        "exceedance_days": exceedance_days,
        "fixed_cents": fixed,
        "volume_cents": volume_cents,
        "bod_cents": bod_cents,
        "ss_cents": ss_cents,
        "variable_cents": variable,
        "surcharge_cents": surcharge_cents,
        "total_cents": fixed + variable + surcharge_cents,
        "total": specs.format_money(fixed + variable + surcharge_cents),
        "partial": bod_assumed or ss_assumed or int(discharge["days"]) == 0,
    }


def create_charge(
    store: Store,
    actor: str | None,
    code: str,
    consent_code: str,
    period_start: str,
    period_end: str,
) -> dict[str, Any]:
    """Persist an estimate as a draft charge; one per consent period."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    estimate = estimate_charge(store, consent_code, period_start, period_end)
    with store.transaction():
        if store.exists("consent_charges", code):
            raise duplicate("consent charge", code)
        clash = store.query_one(
            "SELECT code FROM consent_charges WHERE consent_code = ?"
            " AND period_start = ? AND period_end = ?",
            (estimate["consent_code"], estimate["period_start"], estimate["period_end"]),
        )
        if clash is not None:
            raise duplicate("consent charge period", str(clash["code"]))
        store.execute(
            "INSERT INTO consent_charges (code, consent_code, period_start, period_end,"
            " volume_m3, bod_kg, ss_kg, fixed_cents, variable_cents, surcharge_cents,"
            " total_cents, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?)",
            (
                code,
                estimate["consent_code"],
                estimate["period_start"],
                estimate["period_end"],
                estimate["volume_m3"],
                estimate["bod_kg"],
                estimate["ss_kg"],
                estimate["fixed_cents"],
                estimate["variable_cents"],
                estimate["surcharge_cents"],
                estimate["total_cents"],
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "charge_create",
            "trade_consent",
            str(estimate["consent_code"]),
            f"{code} total_cents={estimate['total_cents']}",
        )
    charge = get_charge(store, code)
    charge["estimate"] = estimate
    return charge


def get_charge(store: Store, code: str) -> dict[str, Any]:
    row = store.fetch_code("consent_charges", "consent charge", code)
    row["total"] = specs.format_money(int(row["total_cents"]))
    return row


def list_charges(
    store: Store, consent_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    filters = specs.code_status_filters(
        "consent_code", consent_code, "consent", status, specs.CHARGE_STATUSES
    )
    rows = store.list_rows("consent_charges", "period_start, code", filters)
    for row in rows:
        row["total"] = specs.format_money(int(row["total_cents"]))
    return rows


def invoice_charge(store: Store, actor: str | None, code: str, invoice_code: str) -> dict[str, Any]:
    """Turn a draft charge into a customer invoice with priced lines.

    The invoice lines carry the fixed, variable and surcharge elements
    separately so the customer can see what strength cost them; the
    invoice total therefore equals the charge total exactly.
    """
    actor = require_actor(actor)
    with store.transaction():
        charge = get_charge(store, code)
        specs.require_transition(
            "consent charge",
            {"draft": ("invoiced",), "invoiced": (), "void": ()},
            str(charge["status"]),
            "invoiced",
        )
        consent = get_consent(store, str(charge["consent_code"]))
        lines: list[tuple[str, float, int]] = [
            (
                f"Trade effluent fixed charge {charge['consent_code']}",
                1.0,
                int(charge["fixed_cents"]),
            ),
            (
                f"Volume and strength {charge['volume_m3']} m3"
                f" BOD {charge['bod_kg']} kg SS {charge['ss_kg']} kg",
                1.0,
                int(charge["variable_cents"]),
            ),
        ]
        if int(charge["surcharge_cents"]):
            lines.append(("Flow exceedance surcharge", 1.0, int(charge["surcharge_cents"])))
        invoice = billing.create_invoice(
            store,
            actor,
            invoice_code,
            str(consent["customer_code"]),
            str(charge["period_start"]),
            str(charge["period_end"]),
            lines,
        )
        if int(invoice["total_cents"]) != int(charge["total_cents"]):
            raise invalid("invoice", "invoice total does not match the charge total")
        store.execute(
            "UPDATE consent_charges SET status = 'invoiced', invoice_code = ? WHERE code = ?",
            (invoice["code"], charge["code"]),
        )
        store.audit(
            actor,
            "charge_invoice",
            "trade_consent",
            str(charge["consent_code"]),
            f"{charge['code']} -> {invoice['code']}",
        )
    result = get_charge(store, code)
    result["invoice"] = invoice
    return result


def void_charge(store: Store, actor: str | None, code: str) -> dict[str, Any]:
    """Void a draft charge; the voided row stays for audit."""
    actor = require_actor(actor)
    with store.transaction():
        charge = get_charge(store, code)
        specs.require_transition(
            "consent charge",
            {"draft": ("void",), "invoiced": (), "void": ()},
            str(charge["status"]),
            "void",
        )
        store.execute(
            "UPDATE consent_charges SET status = 'void' WHERE code = ?", (charge["code"],)
        )
        store.audit(
            actor, "charge_void", "trade_consent", str(charge["consent_code"]), str(charge["code"])
        )
    return get_charge(store, code)


def charge_summary(store: Store, customer_code: str | None = None) -> dict[str, Any]:
    """Charged totals by status, optionally for one customer."""
    customer = specs.optional_code(customer_code, "customer")
    rows = store.query_all(
        "SELECT ch.status, COUNT(*) AS charges,"
        " COALESCE(SUM(ch.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(ch.volume_m3), 0) AS volume_m3"
        " FROM consent_charges ch JOIN trade_consents c ON c.code = ch.consent_code"
        " WHERE (? IS NULL OR c.customer_code = ?)"
        " GROUP BY ch.status ORDER BY ch.status",
        (customer, customer),
    )
    by_status = {str(row["status"]): row for row in rows}
    return {
        "customer_code": customer,
        "by_status": rows,
        "draft_cents": int(by_status.get("draft", {}).get("total_cents", 0)),
        "invoiced_cents": int(by_status.get("invoiced", {}).get("total_cents", 0)),
        "void_cents": int(by_status.get("void", {}).get("total_cents", 0)),
    }
