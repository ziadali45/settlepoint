"""Round 9 edge cases: list filters, guards and incomplete evidence."""

from __future__ import annotations

import pytest

from settlepoint import billing, odour_dispersion, odour_mitigations, trade, trade_risk
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _seed_odour(store: Store) -> None:
    odour_dispersion.create_source(
        store,
        ACTOR,
        "INLET",
        "NORTH",
        "Inlet works",
        "inlet_works",
        10000.0,
        200.0,
        source_h2s_mg_s=50.0,
    )
    odour_dispersion.create_source(
        store, ACTOR, "SLUDGE", "NORTH", "Sludge pad", "sludge_handling", 5000.0, 100.0
    )
    odour_dispersion.create_receptor(
        store, ACTOR, "HOUSES", "NORTH", "Houses", "residential", 500.0, 90.0, 0.5
    )
    odour_dispersion.create_receptor(
        store, ACTOR, "SCHOOL", "NORTH", "School", "school", 300.0, 90.0, 1.0
    )
    odour_dispersion.create_scenario(
        store, ACTOR, "WEST", "NORTH", "West wind", 2.0, 270.0, "d", 20.0
    )
    odour_dispersion.create_scenario(
        store, ACTOR, "EAST", "NORTH", "East wind", 3.0, 90.0, "f", 5.0
    )


def test_odour_lists_frequency_and_run_guards(store: Store, plant: dict[str, object]) -> None:
    _seed_odour(store)
    sources = odour_dispersion.list_sources(store, "NORTH", "active", "inlet_works")
    assert [row["code"] for row in sources] == ["INLET"]
    assert sources[0]["emission_rate_ou_s"] == 10000.0
    assert [row["code"] for row in odour_dispersion.list_sources(store)] == ["INLET", "SLUDGE"]
    receptors = odour_dispersion.list_receptors(store, "NORTH", "active", "school")
    assert [row["code"] for row in receptors] == ["SCHOOL"]
    assert receptors[0]["distance_m"] == 300.0
    # Receptors order by distance, so the school precedes the houses.
    assert [row["code"] for row in odour_dispersion.list_receptors(store, "NORTH")] == [
        "SCHOOL",
        "HOUSES",
    ]
    scenarios = odour_dispersion.list_scenarios(store, "NORTH", "active", "f")
    assert [row["code"] for row in scenarios] == ["EAST"]
    assert scenarios[0]["frequency_pct"] == 5.0
    assert [row["code"] for row in odour_dispersion.list_scenarios(store)] == ["EAST", "WEST"]
    with pytest.raises(DomainError) as exc:
        odour_dispersion.create_scenario(
            store, ACTOR, "TOOOFTEN", "NORTH", "Too often", 2.0, 270.0, "d", 100.1
        )
    assert exc.value.code == "invalid_input"
    assert "frequency_pct" in exc.value.message
    run = odour_dispersion.run_dispersion(
        store, ACTOR, "R1", "INLET", "HOUSES", "WEST", "2026-03-01"
    )
    assert run["predicted_ou_m3"] == 0.6631
    with pytest.raises(DomainError) as exc:
        odour_dispersion.run_dispersion(store, ACTOR, "R1", "INLET", "HOUSES", "WEST", "2026-03-02")
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        odour_dispersion.get_run(store, "NOPE")
    assert exc.value.code == "not_found"


def test_mitigation_lists_and_wrong_source_compare(store: Store, plant: dict[str, object]) -> None:
    _seed_odour(store)
    odour_dispersion.run_dispersion(store, ACTOR, "R1", "INLET", "HOUSES", "WEST", "2026-03-01")
    odour_mitigations.create_mitigation(
        store, ACTOR, "COVER", "INLET", "cover", 75.0, mitigation_cost="12000.50"
    )
    odour_mitigations.create_mitigation(
        store, ACTOR, "SCRUB", "SLUDGE", "scrubber", 50.0, mitigation_cost="10.00"
    )
    inlet = odour_mitigations.list_mitigations(store, "INLET")
    assert [row["code"] for row in inlet] == ["COVER"]
    assert inlet[0]["cost"] == "12000.50"
    assert inlet[0]["cost_cents"] == 1200050
    planned = odour_mitigations.list_mitigations(store, status="planned")
    assert [row["code"] for row in planned] == ["COVER", "SCRUB"]
    assert [row["source_name"] for row in planned] == ["Inlet works", "Sludge pad"]
    assert odour_mitigations.list_mitigations(store, status="active") == []
    with pytest.raises(DomainError) as exc:
        odour_mitigations.compare_mitigation(store, "R1", "SCRUB")
    assert exc.value.code == "invalid_input"
    assert "another source" in exc.value.message


def test_trade_risk_single_day_partial_list_and_not_found(
    store: Store, plant: dict[str, object]
) -> None:
    billing.create_customer(store, ACTOR, "ACME", "Acme Chemicals")
    trade.create_consent(store, ACTOR, "CONS1", "ACME", "NORTH", "2026-01-01", "2027-01-01", 250.0)
    trade.record_discharge(store, ACTOR, "CONS1", "2026-02-01", 100.0)
    first = trade_risk.assess(store, ACTOR, "A1", "CONS1", "2026-03-01")
    # One discharge day cannot show variability: cv 0, flagged partial.
    assert first["discharge_days"] == 1
    assert first["load_variability_cv"] == 0.0
    assert first["mean_utilisation_pct"] == 40.0
    assert first["total_score"] == 0.0
    assert first["band"] == "low"
    assert first["next_inspection_on"] == "2027-03-01"
    assert first["partial"] is True
    second = trade_risk.assess(store, ACTOR, "A2", "CONS1", "2026-03-02", toxic_substance_count=2)
    assert second["substance_score"] == 10.0
    assert second["total_score"] == 10.0
    listed = trade_risk.list_assessments(store, "CONS1", "NORTH", "low", "2026-03-01", "2026-03-31")
    assert [row["code"] for row in listed] == ["A2", "A1"]
    assert listed[0]["partial"] is True
    assert trade_risk.list_assessments(store, band="high") == []
    since = trade_risk.list_assessments(store, since="2026-03-02")
    assert [row["code"] for row in since] == ["A2"]
    with pytest.raises(DomainError) as exc:
        trade_risk.assess(store, ACTOR, "A2", "CONS1", "2026-03-03")
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        trade_risk.get_assessment(store, "NOPE")
    assert exc.value.code == "not_found"
    with pytest.raises(DomainError) as exc:
        trade_risk.get_inspection(store, "NOPE")
    assert exc.value.code == "not_found"
