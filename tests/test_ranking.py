"""Shared ranking shapes: unmeasured plants last, stable ties."""

from __future__ import annotations

import pytest

from settlepoint import plants, ranking
from settlepoint.store import Store
from tests.conftest import ACTOR


def test_pct_and_mean_distinguish_no_data_from_zero() -> None:
    assert ranking.pct(1, 4) == 25.0
    assert ranking.pct(0, 4) == 0.0
    assert ranking.pct(0, 0) is None
    assert ranking.mean([1.0, 2.0, 4.0]) == pytest.approx(2.333)
    assert ranking.mean([]) is None


def test_rank_summaries_puts_unmeasured_last_and_breaks_ties() -> None:
    summaries = [
        {"plant_code": "SOUTH", "score": 90.0},
        {"plant_code": "NORTH", "score": 90.0},
        {"plant_code": "EAST", "score": None},
        {"plant_code": "WEST", "score": 70.0},
    ]
    ranked = ranking.rank_summaries(summaries, "score")
    assert [row["plant_code"] for row in ranked] == ["NORTH", "SOUTH", "WEST", "EAST"]
    ascending = ranking.rank_summaries(summaries, "score", higher_is_better=False)
    assert [row["plant_code"] for row in ascending] == ["WEST", "NORTH", "SOUTH", "EAST"]


def test_monthly_groups_and_problem_days() -> None:
    days = [
        {"read_on": "2026-02-01", "problems": ["low"]},
        {"read_on": "2026-01-15", "problems": []},
        {"read_on": "2026-01-20", "problems": ["low", "high"]},
    ]
    groups = ranking.monthly_groups(days)
    assert [month for month, _ in groups] == ["2026-01", "2026-02"]
    assert len(groups[0][1]) == 2
    assert ranking.problem_days(days, "low") == ["2026-02-01", "2026-01-20"]
    assert ranking.compliance_fields([{"compliant": True}, {"compliant": False}]) == {
        "days": 2,
        "compliant_days": 1,
        "compliance_pct": 50.0,
    }


def test_metric_fields_aggregates_declared_metrics() -> None:
    rows = [
        {"compliant": True, "flow": 10.04, "share": 20.0, "used": 5.0, "made": 8.0},
        {"compliant": False, "flow": 20.02, "share": None, "used": 3.0, "made": 8.0},
    ]
    fields = ranking.metric_fields(
        rows,
        [
            ranking.Metric("mean_flow", "mean", "flow", 1),
            ranking.Metric("total_flow", "total", "flow", 1),
            ranking.Metric("mean_share", "optional_mean", "share", 1),
            ranking.Metric("total_share", "optional_total", "share", 1),
            ranking.Metric("use_pct", "pct_totals", "used", other="made"),
        ],
        compliance=True,
    )
    assert fields == {
        "days": 2,
        "compliant_days": 1,
        "compliance_pct": 50.0,
        "mean_flow": 15.0,
        "total_flow": 30.1,
        "mean_share": 20.0,
        "total_share": 20.0,
        "use_pct": 50.0,
    }
    with pytest.raises(ValueError, match="unknown metric kind"):
        ranking.metric_fields(rows, [ranking.Metric("x", "median", "flow")])


def test_compare_plants_names_best_and_flags_partial(store: Store) -> None:
    plants.create_plant(store, ACTOR, "NORTH", "North Works", 1000.0)
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 1000.0)

    def summary(_store: Store, code: str, _since: str, _until: str) -> dict[str, object]:
        measured = code == "SOUTH"
        return {"plant_code": code, "score": 88.0 if measured else None, "partial": not measured}

    result = ranking.compare_plants(
        store, "2026-03-01", "2026-03-31", summary, "score", "best_score"
    )
    assert result["best_score"] == "SOUTH"
    assert result["partial"] is True
    assert [row["plant_code"] for row in result["plants"]] == ["SOUTH", "NORTH"]
