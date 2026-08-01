"""Pump-station energy optimisation: duty model, runs, reports."""

from __future__ import annotations

import pytest

from settlepoint import (
    assets,
    plants,
    pump_energy,
    pump_energy_curves,
    pump_energy_reports,
    pump_optimisation,
    pump_tariffs,
)
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def seed_station(store: Store) -> None:
    pump_energy.create_station(
        store,
        ACTOR,
        "PS1",
        "NORTH",
        "Inlet pumping station",
        min_flow_m3h=50.0,
        max_flow_m3h=1000.0,
        wet_well_min_m=0.5,
        wet_well_max_m=3.0,
        max_starts_per_hour=4,
        static_head_m=5.0,
    )
    for code, role, efficiency in (("D1", "duty", 80.0), ("D2", "assist", 50.0)):
        assets.create_asset(store, ACTOR, f"PUMP{code[-1]}", "NORTH", f"Pump {code[-1]}", "pump")
        pump_energy.create_duty_point(
            store, ACTOR, code, "PS1", f"PUMP{code[-1]}", role, 400.0, 20.0, 40.0
        )
        for flow in (200.0, 400.0):
            pump_energy_curves.add_curve_point(store, ACTOR, code, flow, 20.0, efficiency)
    pump_tariffs.create_tariff_window(store, ACTOR, "NIGHT", "PS1", "Night", 22, 6, "0.10")
    pump_tariffs.create_tariff_window(store, ACTOR, "DAY", "PS1", "Day", 6, 22, "0.20")


def test_station_duty_curve_and_tariff(store: Store, plant: dict[str, object]) -> None:
    seed_station(store)
    station = pump_energy.get_station(store, "PS1")
    assert station["active_duty_points"] == 2
    assert station["tariff_windows"] == 2
    assert [row["code"] for row in pump_energy.list_stations(store, "NORTH")] == ["PS1"]
    duties = pump_energy.list_duty_points(store, "PS1")
    assert [(row["code"], row["role"], row["curve_points"]) for row in duties] == [
        ("D2", "assist", 2),
        ("D1", "duty", 2),
    ]
    points = pump_energy_curves.list_curve_points(store, "D1")
    assert points[0]["predicted_power_kw"] == 13.625
    assert points[0]["specific_energy_kwh_per_m3"] == 0.068125
    assert points[0]["measured_deviation_pct"] is None
    pump_energy_curves.add_curve_point(
        store, ACTOR, "D1", 200.0, 20.0, 80.0, measured_power_kw=15.0
    )
    assert pump_energy_curves.list_curve_points(store, "D1")[0]["measured_deviation_pct"] == 10.09
    tariffs = pump_tariffs.list_tariff_windows(store, "PS1")
    assert [(row["code"], row["price_per_kwh"], row["overnight"]) for row in tariffs] == [
        ("DAY", "0.2", False),
        ("NIGHT", "0.1", True),
    ]
    assert pump_tariffs.tariff_covers(tariffs[1], 23) is True
    assert pump_tariffs.tariff_covers(tariffs[1], 12) is False
    assert (
        pump_energy_curves.efficiency_at(
            [
                {"flow_m3h": 100.0, "efficiency_pct": 60.0},
                {"flow_m3h": 300.0, "efficiency_pct": 80.0},
            ],
            200.0,
        )
        == 70.0
    )


def test_optimise_picks_efficient_duty_and_prices_savings(
    store: Store, plant: dict[str, object]
) -> None:
    seed_station(store)
    run = pump_optimisation.run_optimisation(
        store, ACTOR, "RUN1", "PS1", "2026-03-01", 360.0, 10.0, 2.0, 1.5, hour=23
    )
    assert run["tariff_code"] == "NIGHT"
    assert run["recommended_duty_codes"] == ["D1"]
    assert run["speed_setpoint_pct"] == 90.0
    assert run["predicted_power_kw"] == 12.262
    assert run["predicted_energy_kwh"] == 24.524
    assert run["volume_m3"] == 720.0
    assert run["specific_energy_kwh_per_m3"] == 0.034061
    assert run["specific_energy_per_m_head"] == 0.003406
    assert run["baseline_energy_kwh"] == 39.24
    assert run["savings_kwh"] == 14.716
    assert run["savings_cents"] == 147
    assert run["savings"] == "1.47"
    assert run["energy_cost_cents"] == 245
    assert run["verdict"] == "optimal"
    assert run["selections"][0]["asset_code"] == "PUMP1"
    assert run["selections"][0]["efficiency_pct"] == 80.0


def test_optimise_pair_when_single_cannot_meet_flow(store: Store, plant: dict[str, object]) -> None:
    seed_station(store)
    run = pump_optimisation.run_optimisation(
        store, ACTOR, "RUN2", "PS1", "2026-03-02", 720.0, 10.0, 1.0, 1.5, hour=12
    )
    assert run["tariff_code"] == "DAY"
    assert run["recommended_duty_codes"] == ["D2", "D1"]
    assert run["speed_setpoint_pct"] == 90.0
    assert run["predicted_power_kw"] == 31.882
    assert run["savings_kwh"] == 0.0
    assert run["verdict"] == "already_optimal"
    runs = pump_optimisation.list_runs(store, "PS1", "2026-03-01", "2026-03-31")
    assert [row["code"] for row in runs] == ["RUN2"]
    assert len(runs[0]["selections"]) == 2


def test_optimise_constraint_refusals(store: Store, plant: dict[str, object]) -> None:
    seed_station(store)
    cases = [
        ({"target_flow_m3h": 10.0}, "invalid_input"),
        ({"target_head_m": 4.0}, "invalid_input"),
        ({"wet_well_level_m": 9.0}, "invalid_input"),
        ({"starts_this_hour": 4}, "conflict"),
        ({"target_flow_m3h": 1000.0}, "conflict"),
        ({"tariff_code": "DAY", "hour": 23}, "conflict"),
    ]
    base: dict[str, object] = {
        "target_flow_m3h": 360.0,
        "target_head_m": 10.0,
        "hours": 1.0,
        "wet_well_level_m": 1.5,
    }
    for index, (override, code) in enumerate(cases):
        args = {**base, **override}
        with pytest.raises(DomainError) as exc:
            pump_optimisation.run_optimisation(
                store,
                ACTOR,
                f"BAD{index}",
                "PS1",
                "2026-03-01",
                float(args["target_flow_m3h"]),
                float(args["target_head_m"]),
                float(args["hours"]),
                float(args["wet_well_level_m"]),
                starts_this_hour=int(args.get("starts_this_hour", 0)),
                tariff_code=args.get("tariff_code"),  # type: ignore[arg-type]
                hour=args.get("hour"),  # type: ignore[arg-type]
            )
        assert exc.value.code == code
    with pytest.raises(DomainError) as exc:
        pump_optimisation.run_optimisation(
            store, None, "NOACTOR", "PS1", "2026-03-01", 360.0, 10.0, 1.0, 1.5
        )
    assert exc.value.code == "actor_required"


def test_duty_point_validation(store: Store, plant: dict[str, object]) -> None:
    seed_station(store)
    assets.create_asset(store, ACTOR, "MOTOR1", "NORTH", "Motor", "motor")
    with pytest.raises(DomainError) as exc:
        pump_energy.create_duty_point(
            store, ACTOR, "D3", "PS1", "MOTOR1", "duty", 100.0, 10.0, 10.0
        )
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        pump_energy.create_duty_point(
            store, ACTOR, "D4", "PS1", "PUMP1", "assist", 100.0, 10.0, 10.0
        )
    assert exc.value.code == "duplicate"
    with pytest.raises(DomainError) as exc:
        pump_tariffs.create_tariff_window(store, ACTOR, "BAD", "PS1", "Bad", 6, 6, "0.10")
    assert exc.value.code == "invalid_input"
    with pytest.raises(DomainError) as exc:
        pump_tariffs.create_tariff_window(store, ACTOR, "BAD2", "PS1", "Bad", 6, 7, "0.123456")
    assert exc.value.code == "invalid_input"
    suspended = pump_energy.set_station_status(store, ACTOR, "PS1", "suspended")
    assert suspended["status"] == "suspended"
    with pytest.raises(DomainError) as exc:
        pump_optimisation.run_optimisation(
            store, ACTOR, "RUNX", "PS1", "2026-03-01", 360.0, 10.0, 1.0, 1.5
        )
    assert exc.value.code == "conflict"


def test_pump_energy_reports(store: Store, plant: dict[str, object]) -> None:
    seed_station(store)
    plants.create_plant(store, ACTOR, "SOUTH", "South Works", 10000.0)
    pump_optimisation.run_optimisation(
        store, ACTOR, "RUN1", "PS1", "2026-03-01", 360.0, 10.0, 2.0, 1.5, hour=23
    )
    pump_optimisation.run_optimisation(
        store, ACTOR, "RUN2", "PS1", "2026-04-01", 720.0, 10.0, 1.0, 1.5, hour=12
    )
    summary = pump_energy_reports.pump_energy_summary(store, "NORTH", "2026-03-01", "2026-04-30")
    assert summary["runs"] == 2
    assert summary["energy_kwh"] == 56.406
    assert summary["volume_m3"] == 1440.0
    assert summary["specific_energy_kwh_per_m3"] == 0.039171
    assert summary["savings_cents"] == 147
    assert summary["optimal_runs"] == 1
    assert summary["by_station"][0]["station_code"] == "PS1"
    assert summary["partial"] is False
    trend = pump_energy_reports.pump_energy_trend(store, "NORTH")
    assert [month["month"] for month in trend["months"]] == ["2026-03", "2026-04"]
    assert trend["total_savings_cents"] == 147
    compare = pump_energy_reports.compare_pump_energy(store, "2026-03-01", "2026-04-30")
    assert compare["best_plant"] == "NORTH"
    assert compare["plants"][1]["plant_code"] == "SOUTH"
    assert compare["plants"][1]["specific_energy_kwh_per_m3"] is None
    assert compare["partial"] is True
    empty = pump_energy_reports.pump_energy_summary(store, "SOUTH", "2026-03-01", "2026-03-31")
    assert empty["partial"] is True
    assert empty["specific_energy_kwh_per_m3"] is None
