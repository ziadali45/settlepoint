"""Drought plans, low-flow observations and stage transitions."""

from __future__ import annotations

import pytest

from settlepoint import drought, drought_reports
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, seed_catchments


def seed_plan(store: Store, code: str = "DRY-NE", catchment: str = "NE") -> dict:
    return drought.create_plan(
        store,
        ACTOR,
        code,
        catchment,
        2000.0,
        1500.0,
        1000.0,
        600.0,
        200,
        min_velocity_ms=0.6,
        expected_per_capita_lpd=150.0,
    )


def observe(store: Store, code: str, day: str, flow: float, **kw: object) -> dict:
    return drought.record_observation(store, ACTOR, code, "DRY-NE", day, flow, **kw)  # type: ignore[arg-type]


def test_plan_creation_and_threshold_refusals(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    plan = seed_plan(store)
    assert plan["catchment_code"] == "NE"
    assert plan["plant_code"] == "NORTH"
    assert plan["current_stage"] == "normal"
    assert plan["stage_since"] is None
    assert plan["latest_observation"] is None
    assert plan["partial"] is True
    with pytest.raises(DomainError) as dup:
        seed_plan(store)
    assert dup.value.code == "duplicate"
    with pytest.raises(DomainError) as second:
        seed_plan(store, code="DRY-2")
    assert second.value.code == "conflict"
    with pytest.raises(DomainError) as order:
        drought.create_plan(store, ACTOR, "DRY-SW", "SW", 2000.0, 900.0, 1000.0, 600.0, 200)
    assert order.value.code == "invalid_input"
    with pytest.raises(DomainError) as missing:
        drought.create_plan(store, ACTOR, "DRY-X", "NOWHERE", 2000.0, 1500.0, 1000.0, 600.0, 200)
    assert missing.value.code == "not_found"
    with pytest.raises(DomainError) as actor:
        drought.create_plan(store, None, "DRY-Y", "SW", 2000.0, 1500.0, 1000.0, 600.0, 200)
    assert actor.value.code == "actor_required"
    with pytest.raises(DomainError) as velocity:
        drought.create_plan(
            store, ACTOR, "DRY-Z", "SW", 2000.0, 1500.0, 1000.0, 600.0, 200, min_velocity_ms=9.0
        )
    assert velocity.value.code == "invalid_input"
    plans = drought.list_plans(store, catchment_code="NE", status="active")
    assert [p["code"] for p in plans] == ["DRY-NE"]
    assert drought.list_plans(store, status="suspended") == []
    with pytest.raises(DomainError) as bad_status:
        drought.list_plans(store, status="archived")
    assert bad_status.value.code == "invalid_input"


def test_observation_verdicts_across_stages(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_plan(store)
    normal = observe(store, "O1", "2026-07-01", 2000.0, temperature_c=18.0)
    assert normal["implied_stage"] == "normal"
    assert normal["flow_ratio_pct"] == 100.0
    assert normal["velocity_ms"] == pytest.approx(0.737, abs=0.001)
    assert normal["sediment_risk"] == "low"
    assert normal["odour_risk"] == "low"
    assert normal["flushing_due"] is False
    assert normal["problems"] == []
    watch = observe(store, "O2", "2026-07-02", 1500.0, temperature_c=16.0)
    assert watch["implied_stage"] == "watch"
    assert watch["sediment_risk"] == "moderate"
    assert watch["odour_risk"] == "moderate"
    assert watch["flushing_due"] is True
    severe = observe(store, "O3", "2026-07-03", 500.0, temperature_c=24.0)
    assert severe["implied_stage"] == "severe"
    assert severe["flow_ratio_pct"] == 25.0
    assert severe["sediment_risk"] == "high"
    assert severe["odour_risk"] == "high"
    assert severe["problems"] == ["sediment_deposition", "septicity_odour"]
    flushed = observe(store, "O4", "2026-07-04", 500.0, temperature_c=10.0, flushed=True)
    assert flushed["flushing_due"] is False
    assert flushed["odour_risk"] == "low"
    dry = observe(store, "O5", "2026-07-05", 0.0, temperature_c=10.0)
    assert dry["problems"] == ["sediment_deposition", "no_flow_recorded"]
    listed = drought.list_observations(store, "DRY-NE", "2026-07-02", "2026-07-03")
    assert [row["code"] for row in listed] == ["O2", "O3"]
    plan = drought.get_plan(store, "dry-ne")
    assert plan["latest_observation"]["code"] == "O5"
    assert plan["partial"] is False


def test_observation_refusals(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_plan(store)
    observe(store, "O1", "2026-07-01", 1200.0)
    with pytest.raises(DomainError) as dup:
        observe(store, "O1", "2026-07-02", 1200.0)
    assert dup.value.code == "duplicate"
    with pytest.raises(DomainError) as same_day:
        observe(store, "O2", "2026-07-01", 1100.0)
    assert same_day.value.code == "conflict"
    with pytest.raises(DomainError) as hot:
        observe(store, "O3", "2026-07-03", 1100.0, temperature_c=46.0)
    assert hot.value.code == "invalid_input"
    with pytest.raises(DomainError) as negative:
        observe(store, "O4", "2026-07-04", -1.0)
    assert negative.value.code == "invalid_input"
    with pytest.raises(DomainError) as flushed:
        observe(store, "O5", "2026-07-05", 1100.0, flushed="yes")
    assert flushed.value.code == "invalid_input"
    suspended = drought.set_plan_status(store, ACTOR, "DRY-NE", "suspended")
    assert suspended["status"] == "suspended"
    with pytest.raises(DomainError) as refused:
        observe(store, "O6", "2026-07-06", 1100.0)
    assert refused.value.code == "conflict"
    with pytest.raises(DomainError) as again:
        drought.set_plan_status(store, ACTOR, "DRY-NE", "suspended")
    assert again.value.code == "invalid_transition"
    assert drought.set_plan_status(store, ACTOR, "DRY-NE", "active")["status"] == "active"


def test_stage_transitions_follow_observations(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_plan(store)
    with pytest.raises(DomainError) as no_obs:
        drought.set_stage(store, ACTOR, "S1", "DRY-NE", "watch", "2026-07-01", "dry spell")
    assert no_obs.value.code == "conflict"
    observe(store, "O1", "2026-07-01", 900.0)
    with pytest.raises(DomainError) as too_far:
        drought.set_stage(store, ACTOR, "S1", "DRY-NE", "severe", "2026-07-01", "dry spell")
    assert too_far.value.code == "conflict"
    plan = drought.set_stage(
        store,
        ACTOR,
        "S1",
        "DRY-NE",
        "restriction",
        "2026-07-01",
        "flow below restriction threshold",
    )
    assert plan["current_stage"] == "restriction"
    assert plan["stage_since"] == "2026-07-01"
    with pytest.raises(DomainError) as same:
        drought.set_stage(store, ACTOR, "S2", "DRY-NE", "restriction", "2026-07-02", "again")
    assert same.value.code == "conflict"
    with pytest.raises(DomainError) as skip_down:
        drought.set_stage(store, ACTOR, "S2", "DRY-NE", "normal", "2026-07-02", "recovered")
    assert skip_down.value.code == "invalid_input"
    with pytest.raises(DomainError) as not_recovered:
        drought.set_stage(store, ACTOR, "S2", "DRY-NE", "watch", "2026-07-02", "recovered")
    assert not_recovered.value.code == "conflict"
    observe(store, "O2", "2026-07-03", 1400.0)
    with pytest.raises(DomainError) as backdated:
        drought.set_stage(store, ACTOR, "S2", "DRY-NE", "watch", "2026-06-30", "recovered")
    assert backdated.value.code == "invalid_input"
    plan = drought.set_stage(
        store, ACTOR, "S2", "DRY-NE", "watch", "2026-07-03", "flow recovered to watch"
    )
    assert plan["current_stage"] == "watch"
    history = drought.stage_history(store, "DRY-NE")
    assert [(h["from_stage"], h["to_stage"]) for h in history] == [
        ("normal", "restriction"),
        ("restriction", "watch"),
    ]
    assert history[0]["reason"] == "flow below restriction threshold"
    with pytest.raises(DomainError) as dup:
        observe(store, "O3", "2026-07-04", 500.0)
        drought.set_stage(store, ACTOR, "S2", "DRY-NE", "severe", "2026-07-04", "collapse")
    assert dup.value.code == "duplicate"


def test_assessment_recommendation_streak_and_slope(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_plan(store)
    empty = drought_reports.assess_plan(store, "DRY-NE")
    assert empty["recommendation"] == "insufficient_data"
    assert empty["partial"] is True
    observe(store, "O1", "2026-07-01", 1800.0)
    observe(store, "O2", "2026-07-02", 1400.0, flushed=True)
    observe(store, "O3", "2026-07-03", 1200.0)
    observe(store, "O4", "2026-07-04", 1000.0)
    result = drought_reports.assess_plan(store, "DRY-NE")
    assert result["current_stage"] == "normal"
    assert result["implied_stage"] == "restriction"
    assert result["recommendation"] == "escalate"
    assert result["recommended_stage"] == "restriction"
    assert result["low_flow_streak_days"] == 3
    assert result["flow_slope_m3d_per_day"] == pytest.approx(-260.0, abs=0.01)
    assert result["days_to_severe_at_slope"] == pytest.approx(1.5, abs=0.05)
    assert result["days_since_flush"] == 2
    assert result["flushing_due"] is True
    assert result["partial"] is False
    drought.set_stage(store, ACTOR, "S1", "DRY-NE", "restriction", "2026-07-04", "escalated")
    observe(store, "O5", "2026-07-05", 1900.0)
    recovered = drought_reports.assess_plan(store, "DRY-NE")
    assert recovered["recommendation"] == "de_escalate"
    assert recovered["recommended_stage"] == "watch"
    assert recovered["low_flow_streak_days"] == 0


def test_water_balance_classifications(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_plan(store)
    empty = drought_reports.water_balance(store, "DRY-NE")
    assert empty["classification"] == "unknown"
    assert empty["expected_sanitary_flow_m3d"] == 1500.0
    assert empty["partial"] is True
    observe(store, "O1", "2026-07-01", 1800.0, rainfall_mm=0.0)
    observe(store, "O2", "2026-07-02", 1900.0, rainfall_mm=0.5)
    observe(store, "O3", "2026-07-03", 2600.0, rainfall_mm=12.0)
    excess = drought_reports.water_balance(store, "DRY-NE")
    assert excess["dry_days"] == 2
    assert excess["mean_dry_flow_m3d"] == 1850.0
    assert excess["balance_m3d"] == 350.0
    assert excess["balance_pct_of_expected"] == pytest.approx(23.3, abs=0.05)
    assert excess["classification"] == "infiltration_excess"
    assert excess["total_rainfall_mm"] == 12.5
    assert excess["partial"] is False
    observe(store, "O4", "2026-08-01", 1000.0, rainfall_mm=0.0)
    deficit = drought_reports.water_balance(store, "DRY-NE", "2026-08-01", "2026-08-31")
    assert deficit["balance_m3d"] == -500.0
    assert deficit["classification"] == "exfiltration_or_under_registration"
    observe(store, "O5", "2026-09-01", 1550.0, rainfall_mm=0.0)
    balanced = drought_reports.water_balance(store, "DRY-NE", "2026-09-01", "2026-09-30")
    assert balanced["classification"] == "balanced"


def test_summary_trend_and_compare(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_plan(store)
    seed_plan(store, code="DRY-SW", catchment="SW")
    empty = drought_reports.plan_summary(store, "DRY-SW")
    assert empty["observations"] == 0
    assert empty["mean_flow_m3d"] is None
    assert empty["partial"] is True
    observe(store, "O1", "2026-07-01", 2000.0, rainfall_mm=2.0)
    observe(store, "O2", "2026-07-02", 500.0, temperature_c=24.0)
    observe(store, "O3", "2026-08-01", 1000.0, flushed=True)
    drought.record_observation(store, ACTOR, "O4", "DRY-SW", "2026-07-01", 1900.0)
    summary = drought_reports.plan_summary(store, "DRY-NE")
    assert summary["observations"] == 3
    assert summary["mean_flow_m3d"] == pytest.approx(1166.7, abs=0.05)
    assert summary["min_flow_m3d"] == 500.0
    assert summary["stage_days"] == {"normal": 1, "watch": 0, "restriction": 1, "severe": 1}
    assert summary["flushing_due_days"] == 1
    assert summary["flushed_days"] == 1
    assert summary["high_sediment_days"] == 1
    assert summary["high_odour_days"] == 1
    assert summary["partial"] is False
    trend = drought_reports.plan_trend(store, "DRY-NE")
    assert [m["month"] for m in trend["months"]] == ["2026-07", "2026-08"]
    assert trend["months"][0]["days"] == 2
    assert trend["months"][0]["mean_flow_m3d"] == 1250.0
    assert trend["months"][0]["low_stage_days"] == 1
    assert trend["months"][1]["mean_flow_ratio_pct"] == 50.0
    compared = drought_reports.compare_plans(store, "2026-07-01", "2026-07-31")
    assert compared["driest_plan"] == "DRY-NE"
    assert [p["plan_code"] for p in compared["plans"]] == ["DRY-NE", "DRY-SW"]
    assert compared["partial"] is False
    with pytest.raises(DomainError) as reversed_range:
        drought_reports.compare_plans(store, "2026-08-01", "2026-07-01")
    assert reversed_range.value.code == "invalid_input"


def test_assessment_edges_and_decommissioned_catchment(
    store: Store, plant: dict[str, object]
) -> None:
    from settlepoint import network

    seed_catchments(store)
    seed_plan(store)
    observe(store, "O1", "2026-07-01", 900.0)
    observe(store, "O2", "2026-07-03", 800.0)
    thin = drought_reports.assess_plan(store, "DRY-NE")
    assert thin["flow_slope_m3d_per_day"] is None
    assert thin["days_to_severe_at_slope"] is None
    assert thin["low_flow_streak_days"] == 1
    assert thin["days_since_flush"] is None
    assert thin["partial"] is True
    observe(store, "O3", "2026-07-04", 500.0)
    severe = drought_reports.assess_plan(store, "DRY-NE")
    assert severe["days_to_severe_at_slope"] == 0.0
    assert severe["implied_stage"] == "severe"
    network.create_catchment(store, ACTOR, "OLD", "NORTH", "Old Town", 10.0, 100)
    network.set_catchment_status(store, ACTOR, "OLD", "decommissioned")
    with pytest.raises(DomainError) as refused:
        drought.create_plan(store, ACTOR, "DRY-OLD", "OLD", 2000.0, 1500.0, 1000.0, 600.0, 200)
    assert refused.value.code == "conflict"
    drought.set_plan_status(store, ACTOR, "DRY-NE", "suspended")
    with pytest.raises(DomainError) as stage_refused:
        drought.set_stage(store, ACTOR, "S9", "DRY-NE", "severe", "2026-07-04", "collapse")
    assert stage_refused.value.code == "conflict"


def test_assessment_maintain_when_stage_matches(store: Store, plant: dict[str, object]) -> None:
    seed_catchments(store)
    seed_plan(store)
    observe(store, "O1", "2026-07-01", 1900.0)
    observe(store, "O2", "2026-07-02", 1950.0)
    observe(store, "O3", "2026-07-03", 2000.0)
    result = drought_reports.assess_plan(store, "DRY-NE")
    assert result["recommendation"] == "maintain"
    assert result["recommended_stage"] == "normal"
    assert result["days_to_severe_at_slope"] is None
    assert result["flushing_due"] is False
