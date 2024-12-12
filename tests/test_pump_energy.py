"""Pump-station energy optimisation: duty model, runs, reports."""

from __future__ import annotations

from settlepoint import assets, pump_energy, pump_optimisation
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
            pump_energy.add_curve_point(store, ACTOR, code, flow, 20.0, efficiency)
    pump_energy.create_tariff_window(store, ACTOR, "NIGHT", "PS1", "Night", 22, 6, "0.10")
    pump_energy.create_tariff_window(store, ACTOR, "DAY", "PS1", "Day", 6, 22, "0.20")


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
    points = pump_energy.list_curve_points(store, "D1")
    assert points[0]["predicted_power_kw"] == 13.625
    assert points[0]["specific_energy_kwh_per_m3"] == 0.068125
    assert points[0]["measured_deviation_pct"] is None
    pump_energy.add_curve_point(store, ACTOR, "D1", 200.0, 20.0, 80.0, measured_power_kw=15.0)
    assert pump_energy.list_curve_points(store, "D1")[0]["measured_deviation_pct"] == 10.09
    tariffs = pump_energy.list_tariff_windows(store, "PS1")
    assert [(row["code"], row["price_per_kwh"], row["overnight"]) for row in tariffs] == [
        ("DAY", "0.2", False),
        ("NIGHT", "0.1", True),
    ]
    assert pump_energy.tariff_covers(tariffs[1], 23) is True
    assert pump_energy.tariff_covers(tariffs[1], 12) is False
    assert (
        pump_energy.efficiency_at(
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
