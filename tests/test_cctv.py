"""Sewer CCTV: defect coding, segment grades, coverage and reports."""

from __future__ import annotations

import pytest

from settlepoint import cctv, cctv_defects, cctv_reports, network, network_assets, plants
from settlepoint.errors import DomainError
from settlepoint.store import Store

ACTOR = "alice"


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> Store:
    network.create_catchment(store, ACTOR, "NE", "NORTH", "North East", 100.0, 10000)
    for code, invert in (("MH1", 52.0), ("MH2", 51.0), ("MH3", 50.0), ("MH4", 49.0)):
        network_assets.create_manhole(store, ACTOR, code, "NE", 3.0, invert + 3.0, invert)
    network_assets.create_pipe(store, ACTOR, "P1", "MH1", "MH2", 300, 100.0, "clay")
    network_assets.create_pipe(store, ACTOR, "P2", "MH2", "MH3", 300, 200.0, "concrete")
    network_assets.create_pipe(store, ACTOR, "P3", "MH3", "MH4", 225, 100.0, "pvc")
    return store


def test_catalogue_and_grade_rules() -> None:
    catalogue = cctv.defect_catalogue()
    assert len(catalogue) == 16
    assert catalogue[0]["category"] == "structural"
    by_code = {row["code"]: row for row in catalogue}
    assert by_code["COL"]["severity"] == 5
    assert by_code["OBS"] == {
        "code": "OBS",
        "category": "service",
        "severity": 4,
        "description": "obstruction reducing bore",
    }
    assert cctv.category_grade([]) == 1
    assert cctv.category_grade([2, 4]) == 4
    assert cctv.category_grade([4, 4, 4]) == 5
    assert cctv.category_grade([5, 5, 5]) == 5
    assert cctv.recommendation(5, 1)["action"] == "replacement"
    assert cctv.recommendation(4, 5)["action"] == "lining"
    assert cctv.recommendation(2, 4)["action"] == "cleaning_jetting"
    assert cctv.recommendation(3, 1)["action"] == "monitor_resurvey"
    assert cctv.recommendation(1, 2)["action"] == "no_action"


def test_survey_coverage_rules(seeded: Store) -> None:
    with pytest.raises(DomainError):
        cctv.create_survey(seeded, ACTOR, "S1", "P1", "2026-01-10", 90.0)
    partial = cctv.create_survey(
        seeded, ACTOR, "S1", "P1", "2026-01-10", 90.0, status="partial", crew="crew-a"
    )
    assert partial["coverage_pct"] == 90.0
    assert partial["overall_grade"] == 1
    with pytest.raises(DomainError):
        cctv.create_survey(seeded, ACTOR, "S2", "P1", "2026-01-11", 101.0)
    complete = cctv.create_survey(seeded, ACTOR, "S2", "P1", "2026-02-10", 96.0)
    assert complete["coverage_pct"] == 96.0
    assert [row["code"] for row in cctv.list_surveys(seeded, pipe_code="P1")] == ["S2", "S1"]


def test_defects_grade_segment_and_recommend(seeded: Store) -> None:
    cctv.create_survey(seeded, ACTOR, "S1", "P1", "2026-01-10", 100.0)
    cctv_defects.add_defect(
        seeded, ACTOR, "D1", "S1", "BRK", 12.5, clock_position=12, extent_pct=30.0
    )
    cctv_defects.add_defect(seeded, ACTOR, "D2", "S1", "ROO", 40.0, clock_position=6)
    defect = cctv_defects.add_defect(seeded, ACTOR, "D3", "S1", "crk", 55.0)
    assert defect["defect_code"] == "CRK"
    assert defect["severity"] == 2
    survey = cctv.get_survey(seeded, "S1")
    assert (survey["structural_grade"], survey["service_grade"]) == (4, 3)
    assert survey["recommendation"]["action"] == "lining"
    segment = cctv_defects.segment_grade(seeded, "P1")
    assert segment["overall_grade"] == 4
    assert segment["partial"] is False
    listed = cctv_defects.list_defects(seeded, survey_code="S1", min_severity=3)
    assert [row["code"] for row in listed] == ["D1", "D2"]
    with pytest.raises(DomainError):
        cctv_defects.add_defect(seeded, ACTOR, "D4", "S1", "XXX", 1.0)
    with pytest.raises(DomainError):
        cctv_defects.add_defect(seeded, ACTOR, "D4", "S1", "CRK", 100.5)
    with pytest.raises(DomainError):
        cctv_defects.add_defect(seeded, ACTOR, "D4", "S1", "CRK", 1.0, clock_position=13)
    unsurveyed = cctv_defects.segment_grade(seeded, "P3")
    assert unsurveyed["recommendation"]["action"] == "survey_first"
    assert unsurveyed["partial"] is True


def test_clustered_severe_defects_bump_grade(seeded: Store) -> None:
    cctv.create_survey(seeded, ACTOR, "S1", "P2", "2026-01-10", 200.0)
    for index, chainage in enumerate((10.0, 60.0, 120.0), start=1):
        cctv_defects.add_defect(seeded, ACTOR, f"D{index}", "S1", "HOL", chainage)
    segment = cctv_defects.segment_grade(seeded, "P2")
    assert segment["structural_grade"] == 5
    assert segment["recommendation"]["action"] == "replacement"


def test_coverage_summary_trend_compare(seeded: Store) -> None:
    plants.create_plant(seeded, ACTOR, "SOUTH", "South Works", 10000.0)
    cctv.create_survey(seeded, ACTOR, "S1", "P1", "2026-01-10", 100.0)
    cctv_defects.add_defect(seeded, ACTOR, "D1", "S1", "OBS", 20.0)
    cctv_defects.add_defect(seeded, ACTOR, "D2", "S1", "DEP", 30.0)
    cctv.create_survey(seeded, ACTOR, "S2", "P2", "2026-02-10", 100.0, status="partial")
    coverage = cctv_reports.cctv_coverage(seeded, "NORTH", "2026-01-01", "2026-12-31")
    assert coverage["pipes"] == 3
    assert coverage["pipe_length_m"] == 400.0
    assert coverage["surveyed_length_m"] == 200.0
    assert coverage["coverage_pct"] == 50.0
    assert coverage["pipes_surveyed"] == 2
    summary = cctv_reports.cctv_summary(seeded, "NORTH", "2026-01-01", "2026-12-31")
    assert summary["surveys"] == 2
    assert summary["defects"] == 2
    assert summary["defects_per_100m"] == 1.0
    assert summary["avg_overall_grade"] == 2.5
    assert summary["grade_distribution"]["4"] == 1
    assert summary["recommendations"] == {"cleaning_jetting": 1, "no_action": 1}
    assert summary["worst_defect_codes"][0]["observations"] == 1
    trend = cctv_reports.cctv_trend(seeded, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-01", "2026-02"]
    assert trend["worst_month"] == "2026-01"
    compared = cctv_reports.compare_cctv(seeded, "2026-01-01", "2026-12-31")
    assert compared["best_coverage"] == "NORTH"
    assert compared["partial"] is True
