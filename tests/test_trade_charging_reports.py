"""Trade-charging reports and CLI: forecast, arrears, watchlist, summary."""

from __future__ import annotations

import pytest

from settlepoint import (
    billing,
    charging,
    charging_charges,
    payments,
    trade,
    trade_charging,
    trade_charging_arrears,
    trade_charging_reports,
    trade_charging_strength,
    trade_discharges,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from settlepoint.trade_charging_forecast import forecast_charge, tariff_what_if
from tests.conftest import ACTOR
from tests.test_trade_charging import seed_charge


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> Store:
    """TE1 March 181250 + April 20000; TE2 March 10000 on 200 m3."""
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")
    trade.create_consent(store, ACTOR, "TE1", "ACME", "NORTH", "2026-01-01", "2026-12-31", 500.0)
    seed_charge(store)
    trade_discharges.record_discharge(store, ACTOR, "TE1", "2026-04-01", 100.0)
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-04-01", "bod5", 200.0, "mg/L")
    trade_discharges.add_discharge_result(store, ACTOR, "TE1", "2026-04-01", "tss", 200.0, "mg/L")
    charging_charges.create_charge(store, ACTOR, "CH2", "TE1", "2026-04-01", "2026-04-30")
    billing.create_customer(store, ACTOR, "BETA", "Beta Dyes")
    trade.create_consent(store, ACTOR, "TE2", "BETA", "NORTH", "2026-01-01", "2026-12-31", 1000.0)
    charging.set_tariff(
        store,
        ACTOR,
        "TE2",
        fixed_cents=5000,
        volume_cents_per_m3=10,
        bod_cents_per_kg=100,
        ss_cents_per_kg=50,
    )
    trade_discharges.record_discharge(store, ACTOR, "TE2", "2026-03-10", 200.0)
    trade_discharges.add_discharge_result(store, ACTOR, "TE2", "2026-03-10", "bod5", 100.0, "mg/L")
    trade_discharges.add_discharge_result(store, ACTOR, "TE2", "2026-03-10", "tss", 100.0, "mg/L")
    charging_charges.create_charge(store, ACTOR, "CH3", "TE2", "2026-03-01", "2026-03-31")
    return store


def test_forecast_scales_variable_element(seeded: Store) -> None:
    forecast = forecast_charge(seeded, "TE1", 4, 31, "2026-03-31")
    assert forecast["basis_start"] == "2026-03-01"
    assert forecast["basis_discharge_days"] == 2
    assert forecast["basis_volume_m3"] == 1000.0
    assert forecast["projected_volume_m3"] == 2000.0
    assert forecast["fixed_cents"] == 10000
    assert forecast["variable_cents"] == 274000
    assert forecast["surcharge_cents"] == 68500
    assert forecast["projected_cents"] == 352500
    assert forecast["projected"] == "3525.00"
    assert forecast["partial"] is False
    empty = forecast_charge(seeded, "TE1", 30, 30, "2026-06-30")
    assert empty["basis_discharge_days"] == 0
    assert empty["projected_cents"] == 10000
    assert empty["partial"] is True
    with pytest.raises(DomainError):
        forecast_charge(seeded, "TE1", 0, 31, "2026-03-31")


def test_tariff_what_if_and_compare(seeded: Store) -> None:
    what_if = tariff_what_if(
        seeded,
        "TE1",
        "2026-03-01",
        "2026-03-31",
        alt_fixed_cents=5000,
        alt_reception_cents_per_m3=10,
        alt_volume_cents_per_m3=10,
        alt_bod_cents_per_kg=100,
        alt_ss_cents_per_kg=50,
        alt_exceedance_surcharge_pct=10.0,
    )
    assert what_if["current_cents"] == 181250
    assert what_if["alternative_cents"] == 85300
    assert what_if["delta_cents"] == -95950
    assert what_if["delta_pct"] == -52.94
    assert what_if["cheaper_under_alternative"] is True
    with pytest.raises(DomainError):
        tariff_what_if(seeded, "TE1", "2026-03-01", "2026-03-31")
    compare = trade_charging_reports.tariff_compare(seeded, "2026-03-01", "2026-03-31")
    assert compare["charged_consents"] == 2
    assert compare["active_consents_without_charge"] == 0
    assert compare["total_cents"] == 191250
    assert compare["partial"] is False
    first, second = compare["consents"]
    assert (first["consent_code"], first["rank"], first["cents_per_m3"]) == ("TE1", 1, 181.25)
    assert first["share_pct"] == 94.77
    assert (second["consent_code"], second["cents_per_m3"]) == ("TE2", 50.0)
    june = trade_charging_reports.tariff_compare(seeded, "2026-06-01", "2026-06-30")
    assert june["active_consents_without_charge"] == 2
    assert june["partial"] is True


def test_trend_and_group_compare(seeded: Store) -> None:
    trend = trade_charging_reports.charging_trend(seeded, "TE1")
    assert [m["month"] for m in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["months"][0]["change_pct"] is None
    assert trend["months"][1]["effective_cents"] == 20000
    assert trend["months"][1]["change_pct"] == -88.97
    assert trend["total_cents"] == 201250
    assert trend["partial"] is False
    by_customer = trade_charging_reports.charging_compare(
        seeded, "2026-03-01", "2026-03-31", "customer"
    )
    assert [(g["group_code"], g["total_cents"]) for g in by_customer["groups"]] == [
        ("ACME", 181250),
        ("BETA", 10000),
    ]
    by_plant = trade_charging_reports.charging_compare(seeded, "2026-03-01", "2026-03-31")
    assert by_plant["groups"][0]["group_code"] == "NORTH"
    assert by_plant["groups"][0]["consents"] == 2
    assert by_plant["total_cents"] == 191250
    with pytest.raises(DomainError):
        trade_charging_reports.charging_compare(seeded, "2026-03-01", "2026-03-31", "river")
    with pytest.raises(DomainError) as excinfo:
        trade_charging_reports.charging_trend(seeded, "NOPE")
    assert excinfo.value.code == "not_found"


def _invoice_march(store: Store) -> None:
    charging_charges.invoice_charge(store, ACTOR, "CH1", "INV1")
    billing.transition_invoice(store, ACTOR, "INV1", "issued")
    payments.record_payment(store, ACTOR, "PAY1", "INV1", "2026-04-15", 81250)


def test_arrears_ageing_and_statement(seeded: Store) -> None:
    _invoice_march(seeded)
    arrears = trade_charging_arrears.arrears_ageing(seeded, None, "2026-06-15")
    assert arrears["outstanding_cents"] == 100000
    assert arrears["overdue_cents"] == 100000
    assert arrears["partial"] is True
    customer = arrears["customers"][0]
    assert customer["customer_code"] == "ACME"
    assert customer["days_31_60"] == 100000
    assert customer["current"] == 0
    invoice = arrears["invoices"][0]
    assert invoice["due_on"] == "2026-04-30"
    assert invoice["days_overdue"] == 46
    assert invoice["bucket"] == "days_31_60"
    current = trade_charging_arrears.arrears_ageing(seeded, "ACME", "2026-04-30")
    assert current["overdue_cents"] == 0
    assert current["invoices"][0]["bucket"] == "current"
    none = trade_charging_arrears.arrears_ageing(seeded, "BETA", "2026-06-15")
    assert none["outstanding_cents"] == 0
    statement = trade_charging_arrears.customer_statement(seeded, "ACME")
    assert statement["charge_count"] == 2
    assert statement["charged_cents"] == 201250
    assert statement["effective_cents"] == 201250
    assert statement["outstanding_cents"] == 100000
    assert statement["partial"] is True


def test_watchlist_reasons(seeded: Store) -> None:
    billing.create_customer(seeded, ACTOR, "GAMMA", "Gamma Plating")
    trade.create_consent(seeded, ACTOR, "TE3", "GAMMA", "NORTH", "2026-01-01", "2026-12-31", 100.0)
    trade_charging.create_campaign(seeded, ACTOR, "CAMP9", "TE1", "2026-03-01", "2026-03-31", 4)
    watchlist = trade_charging_reports.charging_watchlist(seeded, "NORTH", "2026-07-01", 90)
    assert watchlist["active_consents"] == 3
    assert watchlist["flagged_consents"] == 3
    assert watchlist["partial"] is True
    by_code = {row["consent_code"]: row for row in watchlist["flagged"]}
    assert by_code["TE1"]["missing_samples"] == 4
    assert by_code["TE1"]["reasons"] == [
        "stale_strength",
        "missing_campaign_samples",
        "draft_charges",
    ]
    assert "stale_strength" in by_code["TE2"]["reasons"]
    assert by_code["TE3"]["reasons"] == ["no_tariff", "no_strength_results"]
    fresh = trade_charging_reports.charging_watchlist(seeded, "NORTH", "2026-04-02", 90)
    fresh_codes = {row["consent_code"] for row in fresh["flagged"]}
    assert "TE2" in fresh_codes  # draft March charge still uninvoiced


def test_charging_summary(seeded: Store) -> None:
    _invoice_march(seeded)
    trade_charging.create_campaign(seeded, ACTOR, "CAMP1", "TE1", "2026-03-01", "2026-03-31", 2)
    trade_charging.set_campaign_status(seeded, ACTOR, "CAMP1", "active")
    trade_charging.record_sample(
        seeded, ACTOR, "S1", "CAMP1", "2026-03-05", 4, 24.0, sample_bod_mg_l=300.0
    )
    summary = trade_charging_strength.charging_summary(seeded, "NORTH", "2026-03-01", "2026-04-30")
    assert summary["invoiced_cents"] == 181250
    assert summary["draft_cents"] == 30000
    assert summary["surcharge_cents"] == 34250
    assert summary["campaigns"] == 1
    assert summary["planned_samples"] == 2
    assert summary["taken_samples"] == 1
    assert summary["missing_samples"] == 1
    assert summary["reconciliations"] == 0
    assert summary["partial"] is True
    empty = trade_charging_strength.charging_summary(seeded, None, "2026-06-01", "2026-06-30")
    assert empty["draft_cents"] == 0
    assert empty["partial"] is False


def test_arrears_buckets_and_repeated_surcharges(seeded: Store) -> None:
    _invoice_march(seeded)
    for as_of, bucket in (
        ("2026-05-15", "days_1_30"),
        ("2026-07-15", "days_61_90"),
        ("2026-09-01", "days_over_90"),
    ):
        arrears = trade_charging_arrears.arrears_ageing(seeded, "ACME", as_of)
        assert arrears["invoices"][0]["bucket"] == bucket
        assert arrears["customers"][0][bucket] == 100000
    trade_discharges.record_discharge(seeded, ACTOR, "TE1", "2026-05-01", 600.0)
    trade_discharges.add_discharge_result(seeded, ACTOR, "TE1", "2026-05-01", "bod5", 200.0, "mg/L")
    trade_discharges.add_discharge_result(seeded, ACTOR, "TE1", "2026-05-01", "tss", 200.0, "mg/L")
    may = charging_charges.create_charge(seeded, ACTOR, "CH4", "TE1", "2026-05-01", "2026-05-31")
    assert may["surcharge_cents"] > 0
    watchlist = trade_charging_reports.charging_watchlist(seeded, "NORTH", "2026-05-10", 90)
    by_code = {row["consent_code"]: row for row in watchlist["flagged"]}
    assert by_code["TE1"]["surcharge_charges"] == 2
    assert "repeated_surcharges" in by_code["TE1"]["reasons"]
    with pytest.raises(DomainError):
        tariff_what_if(seeded, "TE1", "2026-03-01", "2026-03-31", alt_fixed_cents=-1)
    with pytest.raises(DomainError):
        tariff_what_if(
            seeded,
            "TE1",
            "2026-03-01",
            "2026-03-31",
            alt_fixed_cents=100,
            alt_exceedance_surcharge_pct=1001.0,
        )
