"""DBP locations, species results, LRAA, formation and investigations."""

from __future__ import annotations

import pytest

from settlepoint import dbp, dbp_investigations, dbp_reports, plants, sediment_dbp_reports
from settlepoint.store import Store
from tests.conftest import ACTOR
from tests.test_flushing import expect


def species(tthm: float, haa5: float) -> dict[str, float]:
    """Split totals into species in fixed proportions."""
    return {
        "chloroform_ug_l": tthm * 0.5,
        "bromodichloromethane_ug_l": tthm * 0.25,
        "dibromochloromethane_ug_l": tthm * 0.125,
        "bromoform_ug_l": tthm * 0.125,
        "monochloroacetic_ug_l": haa5 * 0.25,
        "dichloroacetic_ug_l": haa5 * 0.375,
        "trichloroacetic_ug_l": haa5 * 0.25,
        "monobromoacetic_ug_l": haa5 * 0.0625,
        "dibromoacetic_ug_l": haa5 * 0.0625,
    }


def seed_results(store: Store) -> None:
    dbp.create_location(store, ACTOR, "LOC1", "NORTH", "Final effluent", "effluent", 90)
    for code, day, tthm, haa5, dose, residual, toc in (
        ("R1", "2025-02-01", 60.0, 40.0, 2.0, 1.0, 4.0),
        ("R2", "2025-05-01", 80.0, 50.0, 3.0, 1.5, 6.0),
        ("R3", "2025-08-01", 100.0, 70.0, 4.0, 2.0, 8.0),
        ("R4", "2025-11-01", 60.0, 40.0, 2.0, 1.0, 4.0),
    ):
        dbp.record_result(
            store, ACTOR, code, "LOC1", day, dose, residual, toc, **species(tthm, haa5)
        )


@pytest.fixture()
def monitored(store: Store, plant: dict[str, object]) -> Store:
    seed_results(store)
    return store


def test_location_and_result_values(monitored: Store) -> None:
    location = dbp.get_location(monitored, "LOC1")
    assert location["results"] == 4
    assert location["latest_sampled_on"] == "2025-11-01"
    assert location["latest_tthm_ug_l"] == 60.0
    assert [loc["code"] for loc in dbp.list_locations(monitored, "NORTH")] == ["LOC1"]
    results = dbp.list_results(monitored, "LOC1")
    assert [r["tthm_ug_l"] for r in results] == [60.0, 80.0, 100.0, 60.0]
    assert results[0]["compliant"] is True
    assert results[0]["tthm_headroom_pct"] == 25.0
    assert results[0]["brominated_thm_pct"] == 50.0
    assert results[2]["problems"] == ["tthm_above_limit", "haa5_above_limit"]
    assert dbp.set_location_status(monitored, ACTOR, "LOC1", "suspended")["status"] == "suspended"
    assert dbp.set_location_status(monitored, ACTOR, "LOC1", "active")["status"] == "active"
    expect("not_found", lambda: dbp.get_location(monitored, "NOPE"))


def test_lraa_and_formation(monitored: Store) -> None:
    average = dbp_reports.lraa(monitored, "LOC1", "2025-12-31")
    assert [q["quarter"] for q in average["quarters"]] == [
        "2025-Q1",
        "2025-Q2",
        "2025-Q3",
        "2025-Q4",
    ]
    assert average["tthm_lraa_ug_l"] == 75.0
    assert average["haa5_lraa_ug_l"] == 50.0
    assert average["tthm_fraction_of_limit"] == 0.9375
    assert average["haa5_fraction_of_limit"] == 0.8333
    assert average["compliant"] is True
    assert average["partial"] is False
    early = dbp_reports.lraa(monitored, "LOC1", "2025-06-01")
    assert early["quarters_present"] == 2
    assert early["tthm_lraa_ug_l"] == 70.0
    assert early["partial"] is True
    formation = dbp_reports.formation(monitored, "NORTH", "2025-01-01", "2025-12-31")
    assert formation["results"] == 4
    assert formation["correlations"]["dose_mg_l"]["tthm_r"] == 1.0
    assert formation["correlations"]["toc_mg_l"]["haa5_r"] == 0.9847
    assert formation["correlations"]["temperature_c"]["tthm_r"] is None
    assert formation["strongest_tthm_driver"] == "dose_mg_l"
    assert formation["partial"] is False
    thin = dbp_reports.formation(monitored, "NORTH", "2025-01-01", "2025-03-31")
    assert thin["partial"] is True
    assert thin["correlations"]["dose_mg_l"]["tthm_r"] is None


def test_dbp_reports_and_watchlist(monitored: Store) -> None:
    summary = sediment_dbp_reports.dbp_summary(monitored, "NORTH", "2025-01-01", "2025-12-31")
    assert summary["mean_tthm_ug_l"] == 75.0
    assert summary["max_tthm_ug_l"] == 100.0
    assert summary["mean_haa5_ug_l"] == 50.0
    assert summary["exceedance_results"] == 1
    assert summary["partial"] is False
    trend = sediment_dbp_reports.dbp_trend(monitored, "NORTH")
    assert [m["month"] for m in trend["months"]] == ["2025-02", "2025-05", "2025-08", "2025-11"]
    assert trend["months"][2]["exceedance_results"] == 1
    plants.create_plant(monitored, ACTOR, "SOUTH", "South Works", 10000.0)
    compare = sediment_dbp_reports.dbp_compare(monitored, "2025-01-01", "2025-12-31")
    assert compare["best_plant"] == "NORTH"
    assert compare["partial"] is True
    watch = sediment_dbp_reports.dbp_watchlist(monitored, "2026-03-01")
    assert watch["locations"][0]["location_code"] == "LOC1"
    assert watch["locations"][0]["reasons"] == [
        "tthm_lraa_near_limit",
        "haa5_lraa_near_limit",
        "result_overdue",
    ]
    assert watch["partial"] is False


def test_investigation_lifecycle(monitored: Store) -> None:
    case = dbp_investigations.create_investigation(
        monitored, ACTOR, "INV1", "LOC1", "2025-09-01", "result_exceedance", "sam"
    )
    assert case["status"] == "open"
    assert case["plant_code"] == "NORTH"
    assert (
        dbp_investigations.set_investigation_status(monitored, ACTOR, "INV1", "investigating")[
            "status"
        ]
        == "investigating"
    )
    expect(
        "invalid_input",
        lambda: dbp_investigations.set_investigation_status(monitored, ACTOR, "INV1", "closed"),
    )
    dbp_investigations.set_investigation_status(monitored, ACTOR, "INV1", "action_planned")
    closed = dbp_investigations.set_investigation_status(
        monitored,
        ACTOR,
        "INV1",
        "closed",
        investigation_resolution="dose trimmed and TOC removal improved",
        investigation_closed_on="2025-10-01",
    )
    assert closed["closed_on"] == "2025-10-01"
    assert [
        i["code"] for i in dbp_investigations.list_investigations(monitored, "NORTH", "closed")
    ] == ["INV1"]
    expect(
        "invalid_transition",
        lambda: dbp_investigations.set_investigation_status(
            monitored, ACTOR, "INV1", "investigating"
        ),
    )
    summary = sediment_dbp_reports.dbp_summary(monitored, "NORTH", "2025-01-01", "2025-12-31")
    assert summary["open_investigations"] == 0


def test_dbp_refusals(monitored: Store) -> None:
    good = species(40.0, 20.0)
    missing = dict(good)
    del missing["bromoform_ug_l"]
    expect(
        "invalid_input",
        lambda: dbp.record_result(
            monitored, ACTOR, "R9", "LOC1", "2026-01-01", 2.0, 1.0, 4.0, **missing
        ),
    )
    expect(
        "invalid_input",
        lambda: dbp.record_result(
            monitored, ACTOR, "R9", "LOC1", "2026-01-01", 2.0, 1.0, 4.0, **good, bromate_ug_l=1.0
        ),
    )
    expect(
        "invalid_input",
        lambda: dbp.record_result(
            monitored, ACTOR, "R9", "LOC1", "2026-01-01", 1.0, 2.0, 4.0, **good
        ),
    )
    expect(
        "conflict",
        lambda: dbp.record_result(
            monitored, ACTOR, "R9", "LOC1", "2025-02-01", 2.0, 1.0, 4.0, **good
        ),
    )
    expect(
        "duplicate",
        lambda: dbp.record_result(
            monitored, ACTOR, "R1", "LOC1", "2026-01-01", 2.0, 1.0, 4.0, **good
        ),
    )
    expect(
        "invalid_input",
        lambda: dbp.record_result(
            monitored,
            ACTOR,
            "R9",
            "LOC1",
            "2026-01-01",
            2.0,
            1.0,
            4.0,
            result_temperature_c=50.0,
            **good,
        ),
    )
    expect(
        "invalid_input",
        lambda: dbp.record_result(
            monitored, ACTOR, "R9", "LOC1", "2026-01-01", 2.0, 1.0, 4.0, result_ph=15.0, **good
        ),
    )
    dbp.create_location(monitored, ACTOR, "LOC2", "NORTH", "Old tap", "distribution", 90)
    dbp.set_location_status(monitored, ACTOR, "LOC2", "retired")
    expect(
        "conflict",
        lambda: dbp.record_result(
            monitored, ACTOR, "R9", "LOC2", "2026-01-01", 2.0, 1.0, 4.0, **good
        ),
    )
    watch = sediment_dbp_reports.dbp_watchlist(monitored, "2026-03-01")
    assert "LOC2" not in [loc["location_code"] for loc in watch["locations"]]
    dbp_investigations.create_investigation(
        monitored, ACTOR, "INV9", "LOC1", "2026-01-10", "watchlist", "sam"
    )
    expect(
        "invalid_input",
        lambda: dbp_investigations.set_investigation_status(
            monitored,
            ACTOR,
            "INV9",
            "closed",
            investigation_resolution="done",
            investigation_closed_on="2026-01-01",
        ),
    )
