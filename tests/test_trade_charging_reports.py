"""Trade-charging reports and CLI: forecast, arrears, watchlist, summary."""

from __future__ import annotations

import pytest

from settlepoint import billing, charging, trade, trade_charging_reports
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_trade_charging import seed_charge


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> Store:
    """TE1 March 181250 + April 20000; TE2 March 10000 on 200 m3."""
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")
    trade.create_consent(store, ACTOR, "TE1", "ACME", "NORTH", "2026-01-01", "2026-12-31", 500.0)
    seed_charge(store)
    trade.record_discharge(store, ACTOR, "TE1", "2026-04-01", 100.0)
    trade.add_discharge_result(store, ACTOR, "TE1", "2026-04-01", "bod5", 200.0, "mg/L")
    trade.add_discharge_result(store, ACTOR, "TE1", "2026-04-01", "tss", 200.0, "mg/L")
    charging.create_charge(store, ACTOR, "CH2", "TE1", "2026-04-01", "2026-04-30")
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
    trade.record_discharge(store, ACTOR, "TE2", "2026-03-10", 200.0)
    trade.add_discharge_result(store, ACTOR, "TE2", "2026-03-10", "bod5", 100.0, "mg/L")
    trade.add_discharge_result(store, ACTOR, "TE2", "2026-03-10", "tss", 100.0, "mg/L")
    charging.create_charge(store, ACTOR, "CH3", "TE2", "2026-03-01", "2026-03-31")
    return store


def test_forecast_scales_variable_element(seeded: Store) -> None:
    forecast = trade_charging_reports.forecast_charge(seeded, "TE1", 4, 31, "2026-03-31")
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
    empty = trade_charging_reports.forecast_charge(seeded, "TE1", 30, 30, "2026-06-30")
    assert empty["basis_discharge_days"] == 0
    assert empty["projected_cents"] == 10000
    assert empty["partial"] is True
    with pytest.raises(DomainError):
        trade_charging_reports.forecast_charge(seeded, "TE1", 0, 31, "2026-03-31")


def test_tariff_what_if_and_compare(seeded: Store) -> None:
    what_if = trade_charging_reports.tariff_what_if(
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
        trade_charging_reports.tariff_what_if(seeded, "TE1", "2026-03-01", "2026-03-31")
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
