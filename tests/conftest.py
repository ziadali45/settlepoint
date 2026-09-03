"""Shared fixtures: a fresh database, a seeded plant, and CLI helpers."""

from __future__ import annotations

import json
import shlex
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from settlepoint import (
    billing,
    compliance,
    compliance_samples,
    hydro_cal_events,
    hydro_cal_points,
    network,
    permit_terms,
    plants,
)
from settlepoint.cli import main

# Re-exported with Store below: the edge modules take the imports
# they all share from here, alongside ACTOR, Row and the seeders.
from settlepoint.errors import DomainError as DomainError
from settlepoint.store import Store

ACTOR = "alice"
PERMIT_DAY = date(2026, 1, 1)
Row = dict[str, Any]


def seed_bod_pair(store: Store, plant_code: str = "NORTH", on_date: str = "2026-03-01") -> None:
    """Influent 300 mg/L and effluent 20 mg/L BOD5 samples on one day."""
    compliance_samples.create_sample(
        store, ACTOR, "IN1", plant_code, "influent", f"{on_date}T08:00:00Z", "sam"
    )
    compliance_samples.add_result(store, ACTOR, "IN1", "bod5", 300.0, "mg/L")
    compliance_samples.create_sample(
        store, ACTOR, "OUT1", plant_code, "effluent", f"{on_date}T09:00:00Z", "sam"
    )
    compliance_samples.add_result(store, ACTOR, "OUT1", "bod5", 20.0, "mg/L")


def seed_flow_days(store: Store, plant_code: str = "NORTH", flow_m3: float = 20000.0) -> None:
    """Two March days at a steady flow, for per-megalitre metrics."""
    billing.record_flow(store, ACTOR, plant_code, "2026-03-01", flow_m3)
    billing.record_flow(store, ACTOR, plant_code, "2026-03-02", flow_m3)


def seed_catchments(store: Store, plant_code: str = "NORTH") -> None:
    """North-east and south-west catchments of the seeded plant."""
    network.create_catchment(store, ACTOR, "NE", plant_code, "North East", 100.0, 10000)
    network.create_catchment(store, ACTOR, "SW", plant_code, "South West", 50.0, 4000)


# A clean hydrograph shape the calibration model tracks closely.
HYDRO_GOOD_SERIES = ((10.0, 11.0), (30.0, 29.0), (50.0, 52.0), (30.0, 28.0), (12.0, 13.0))


def seed_hydro_event(
    store: Store,
    code: str = "CAL1",
    model: str = "M1",
    kind: str = "calibration",
    series: tuple[tuple[float, float], ...] = HYDRO_GOOD_SERIES,
    monitor: str = "MON1",
    started: str = "2026-02-01",
    accept: bool = True,
    *,
    monitor_kind: str = "flow_depth",
    rainfall_mm: float = 18.5,
    antecedent_dry_days: int = 3,
    depths: bool = True,
) -> Row:
    """One hydro-cal event with its points, accepted unless told not to.

    Defaults are the flow-and-depth event the register tests seed;
    the edge tests ask for the plainer flow-only event instead.
    """
    event = hydro_cal_events.create_event(
        store,
        ACTOR,
        code,
        model,
        kind,
        monitor,
        monitor_kind,
        started,
        started,
        event_rainfall_mm=rainfall_mm,
        event_antecedent_dry_days=antecedent_dry_days,
    )
    for index, (observed, modelled) in enumerate(series):
        hydro_cal_points.add_point(
            store,
            ACTOR,
            code,
            f"{started}T{index:02d}:00:00Z",
            observed,
            modelled,
            point_observed_depth_m=observed / 50.0 if depths else None,
            point_modelled_depth_m=modelled / 50.0 if depths else None,
        )
    if accept:
        event = hydro_cal_points.accept_event(store, ACTOR, code)
    return event


def seed_weekly_effluent(
    store: Store,
    values: list[float],
    start: date = PERMIT_DAY,
    prefix: str = "OUT",
    parameter: str = "bod5",
    sampled_time: str = "09:00:00",
) -> None:
    """Weekly effluent results for NORTH, coded ``prefix`` plus index."""
    for index, value in enumerate(values):
        day = start + timedelta(days=7 * index)
        code = f"{prefix}{index}"
        compliance_samples.create_sample(
            store, ACTOR, code, "NORTH", "effluent", f"{day.isoformat()}T{sampled_time}Z", "sam"
        )
        compliance_samples.add_result(store, ACTOR, code, parameter, value, "mg/L")


def seed_active_permit_term(store: Store, limit: float = 25.0) -> None:
    """Permit P1 for NORTH with active BOD5 term T1 at ``limit`` mg/L."""
    compliance.create_permit(store, ACTOR, "P1", "NORTH", "EA", "2026-01-01", "2030-12-31")
    permit_terms.create_term(store, ACTOR, "T1", "P1", "bod5", limit, "mg/L", "2026-01-01")
    permit_terms.set_term_status(store, ACTOR, "T1", "active")


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    with Store(tmp_path / "test.db") as db:
        yield db


@pytest.fixture()
def plant(store: Store) -> dict[str, object]:
    return plants.create_plant(store, ACTOR, "NORTH", "North Works", 42000.0)


@pytest.fixture()
def db(tmp_path: Path) -> str:
    """A CLI database with plant NORTH already created."""
    path = str(tmp_path / "cli.db")
    assert main(["--db", path, "--actor", ACTOR, "init"]) == 0
    assert (
        main(
            [
                "--db",
                path,
                "--actor",
                ACTOR,
                "plant",
                "add",
                "NORTH",
                "North Works",
                "--design-flow-m3d",
                "42000",
            ]
        )
        == 0
    )
    return path


def run_json(db: str, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, object]:
    """Run one CLI command in JSON mode; return (exit code, payload)."""
    code = main(["--db", db, "--actor", ACTOR, "--json", *args])
    return code, json.loads(capsys.readouterr().out)


def run_cli_text(db: str, *args: str) -> int:
    """Run one CLI command in text mode; return its exit code."""
    return main(["--db", db, "--actor", ACTOR, *args])


CliRunner = Callable[..., tuple[int, object]]


def cli_ok_command(cli_ok: CliRunner, command: str) -> Any:
    """Run one shell-split CLI command string, asserting success."""
    return cli_ok(*shlex.split(command))


def cli_command(cli: CliRunner, command: str) -> tuple[int, Any]:
    """Run one shell-split CLI command string; return its exit."""
    return cli(*shlex.split(command))


def seed_commands(cli_ok: CliRunner, commands: tuple[str, ...]) -> None:
    """Run a declared table of seed commands, each asserting success."""
    for command in commands:
        cli_ok_command(cli_ok, command)


def seed_network_cli(
    cli_ok: CliRunner,
    area_ha: str = "100",
    manholes: tuple[tuple[str, str, str, str], ...] = (
        ("MH1", "3", "55", "52"),
        ("MH2", "3", "54", "51"),
    ),
    pipe_length_m: str | None = None,
) -> None:
    """Catchment NE with two manholes, plus pipe P1 when asked."""
    seed_commands(
        cli_ok,
        (
            f"catchment add NE --plant NORTH 'North East' --area-ha {area_ha}",
            *(
                f"manhole add {code} --catchment NE --depth-m {depth}"
                f" --cover-level-m {cover} --invert-level-m {invert}"
                for code, depth, cover, invert in manholes
            ),
        ),
    )
    if pipe_length_m is not None:
        cli_ok_command(
            cli_ok,
            "pipe add P1 --upstream MH1 --downstream MH2 --diameter-mm 300"
            f" --length-m {pipe_length_m} --material clay",
        )


def seed_sludge_route_cli(cli_ok: CliRunner) -> None:
    """Two outlets and one dewatered batch, for route planning."""
    outlet = (
        "--plant NORTH {name} {route} --distance-km {km}"
        " --weekly-capacity-wet-tonnes {cap} --gate-fee {fee} --haul-rate 0.50"
        " --min-dry-solids-pct 15 --max-dry-solids-pct 40"
    )
    seed_commands(
        cli_ok,
        (
            "sludge-route outlet-add LAND "
            + outlet.format(
                name="'Land site'", route="land_application", km=10, cap=30, fee="40.00"
            ),
            "sludge-route outlet-add COMP "
            + outlet.format(name="'Compost site'", route="composting", km=40, cap=100, fee="30.00"),
            "sludge add B1 --plant NORTH --produced-on 2026-03-02"
            " --wet-tonnes 40 --dry-solids-pct 25",
            "sludge transition B1 dewatered",
        ),
    )


@pytest.fixture()
def cli(db: str, capsys: pytest.CaptureFixture[str]) -> CliRunner:
    """JSON CLI runner bound to the seeded database."""
    capsys.readouterr()

    def run(*args: str) -> tuple[int, object]:
        return run_json(db, capsys, *args)

    return run


@pytest.fixture()
def cli_ok(cli: CliRunner) -> Callable[..., object]:
    """Like ``cli`` but asserts success and returns only the payload."""

    def run(*args: str) -> object:
        code, payload = cli(*args)
        assert code == 0, payload
        return payload

    return run


def assert_daily_cli(
    cli: CliRunner,
    cli_ok: Callable[..., object],
    group: str,
    good: str,
    bad: str,
    *,
    verdict: str,
    summary_key: str,
    summary_value: object,
    list_command: str,
    best_key: str,
) -> None:
    """The daily-reading CLI scenario every such group repeats.

    A performing day records cleanly, a failing day exits 1 with
    the verdict false, the summary over both exits 1 with the
    stated aggregate, and readings, trend and compare answer for
    the seeded plant. ``good``/``bad`` are the record arguments as
    one string each (no quoted values), split on whitespace.
    """
    payload = cli_ok(group, "record", *good.split())
    assert payload[verdict] is True  # type: ignore[index]
    code, payload = cli(group, "record", *bad.split())
    assert code == 1
    assert payload[verdict] is False  # type: ignore[index]
    code, summary = cli(group, "summary", "--plant", "NORTH")
    assert code == 1
    assert summary[summary_key] == summary_value  # type: ignore[index]
    assert cli_ok(group, list_command, "--plant", "NORTH")
    assert cli_ok(group, "trend", "--plant", "NORTH")["months"]  # type: ignore[index]
    _code, compared = cli(group, "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert compared[best_key] == "NORTH"  # type: ignore[index]


def assert_asset_cli(
    cli: CliRunner,
    cli_ok: Callable[..., object],
    group: str,
    code: str,
    add: str,
    record: str,
    *,
    day_key: str,
    day_value: object,
    latest_key: str,
    latest_value: object,
    capacity: tuple[str, str, object] | None = None,
) -> None:
    """The asset CLI scenario the daily-reading assets repeat.

    Add the asset, record one day with the stated derived value,
    then show/list/readings/summary agree, capacity (when the
    group has one) covers the stated peak, and the asset can be
    put on standby. ``add``/``record`` are argument strings split
    with shlex, so quoted names survive.
    """
    cli_ok(group, "add", code, *shlex.split(add))
    day = cli_ok(group, "record", code, *shlex.split(record))
    assert day[day_key] == day_value  # type: ignore[index]
    assert cli_ok(group, "show", code)[latest_key] == latest_value  # type: ignore[index]
    assert cli_ok(group, "list", "--plant", "NORTH")
    assert cli_ok(group, "readings", code)
    exit_code, summary = cli(group, "summary", code)
    assert exit_code == 0
    assert summary["days"] == 1  # type: ignore[index]
    if capacity is not None:
        peak, capacity_key, capacity_value = capacity
        assessed = cli_ok(group, "capacity", "--plant", "NORTH", "--peak-flow-m3d", peak)
        assert assessed[capacity_key] == capacity_value  # type: ignore[index]
        assert assessed["covers_peak"] is True  # type: ignore[index]
    assert cli_ok(group, "status", code, "standby")["status"] == "standby"  # type: ignore[index]


def assert_daily_plan_cli(
    cli: CliRunner,
    cli_ok: Callable[..., object],
    group: str,
    record: str,
    *,
    day_key: str,
    day_value: object,
    plan: str,
    plan_key: str,
    best_key: str,
) -> None:
    """The daily-reading-plus-plan CLI scenario two groups repeat.

    Record one day with the stated derived value, then readings,
    summary, trend, the group's plan command and the March plant
    comparison all answer for the seeded plant. ``record`` and
    ``plan`` are argument strings split with shlex.
    """
    day = cli_ok(group, "record", *shlex.split(record))
    assert day[day_key] == day_value  # type: ignore[index]
    assert cli_ok(group, "readings", "--plant", "NORTH")
    code, summary = cli(group, "summary", "--plant", "NORTH")
    assert code == 0
    assert summary["days"] == 1  # type: ignore[index]
    assert cli_ok(group, "trend", "--plant", "NORTH")["months"]  # type: ignore[index]
    assert cli_ok(group, *shlex.split(plan))[plan_key] > 0  # type: ignore[index]
    code, compared = cli(group, "compare", "--since", "2026-03-01", "--until", "2026-03-31")
    assert code == 0
    assert compared[best_key] == "NORTH"  # type: ignore[index]


def assert_trend_cli(
    cli_ok: Callable[..., object],
    group: str,
    record: str,
    *,
    best_key: str,
    month_key: str,
    month_value: object,
) -> None:
    """Record one March entry; the trend names March and its value."""
    cli_ok(group, "record", *shlex.split(record))
    trend = cli_ok(group, "trend", "--plant", "NORTH")
    assert trend[best_key] == "2026-03"  # type: ignore[index]
    assert trend["months"][0][month_key] == month_value  # type: ignore[index]
