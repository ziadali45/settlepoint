"""Sewer-network CLI behaviour through the real entry point."""

from __future__ import annotations

from collections.abc import Callable

from tests.conftest import CliRunner


def _add_catchment(cli_ok: Callable[..., object]) -> None:
    cli_ok("catchment", "add", "NE", "--plant", "NORTH", "North East", "--area-ha", "125.5")


def _seed_network(cli_ok: Callable[..., object]) -> None:
    _add_catchment(cli_ok)
    for code, depth, cover, invert in (
        ("MH1", "3.2", "52.4", "49.2"),
        ("MH2", "3.4", "51.8", "48.4"),
    ):
        cli_ok(
            "manhole",
            "add",
            code,
            "--catchment",
            "NE",
            "--depth-m",
            depth,
            "--cover-level-m",
            cover,
            "--invert-level-m",
            invert,
        )


def _add_pipe(cli_ok: Callable[..., object]) -> object:
    return cli_ok(
        "pipe",
        "add",
        "P1",
        "--upstream",
        "MH1",
        "--downstream",
        "MH2",
        "--diameter-mm",
        "300",
        "--length-m",
        "80",
        "--material",
        "clay",
    )


def test_catchment_cli_round_trip(cli_ok: Callable[..., object]) -> None:
    payload = cli_ok(
        "catchment",
        "add",
        "NE",
        "--plant",
        "NORTH",
        "North East",
        "--area-ha",
        "125.5",
        "--population-equivalent",
        "42000",
    )
    assert payload["code"] == "NE"  # type: ignore[index]
    payload = cli_ok("catchment", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["NE"]  # type: ignore[union-attr]
    payload = cli_ok("catchment", "status", "NE", "offline")
    assert payload["status"] == "offline"  # type: ignore[index]
    payload = cli_ok("catchment", "show", "NE")
    assert payload["population_equivalent"] == 42000  # type: ignore[index]


def test_manhole_cli_round_trip(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    _add_catchment(cli_ok)
    payload = cli_ok(
        "manhole",
        "add",
        "MH1",
        "--catchment",
        "NE",
        "--depth-m",
        "3.2",
        "--cover-level-m",
        "52.4",
        "--invert-level-m",
        "49.2",
        "--location",
        "High Street",
    )
    assert payload["computed_depth_m"] == 3.2  # type: ignore[index]
    payload = cli_ok("manhole", "list", "--catchment", "NE")
    assert [row["code"] for row in payload] == ["MH1"]  # type: ignore[union-attr]
    payload = cli_ok("manhole", "status", "MH1", "blocked")
    assert payload["status"] == "blocked"  # type: ignore[index]
    # Inconsistent levels are refused with exit 2.
    code, payload = cli(
        "manhole",
        "add",
        "MH2",
        "--catchment",
        "NE",
        "--depth-m",
        "1.0",
        "--cover-level-m",
        "52.4",
        "--invert-level-m",
        "49.2",
    )
    assert code == 2
    assert payload["error"] == "invalid_input"  # type: ignore[index]


def test_pipe_cli_round_trip(cli_ok: Callable[..., object]) -> None:
    _seed_network(cli_ok)
    payload = _add_pipe(cli_ok)
    assert payload["gradient_pct"] == 1.0  # type: ignore[index]
    payload = cli_ok("pipe", "list", "--catchment", "NE")
    assert [row["code"] for row in payload] == ["P1"]  # type: ignore[union-attr]
    payload = cli_ok("pipe", "show", "P1")
    assert payload["material"] == "clay"  # type: ignore[index]
    payload = cli_ok("pipe", "status", "P1", "out_of_service")
    assert payload["status"] == "out_of_service"  # type: ignore[index]


def test_inspection_cli_round_trip(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    _seed_network(cli_ok)
    _add_pipe(cli_ok)
    # Never inspected: due list is a negative answer.
    code, payload = cli("inspection", "due", "--as-of", "2026-06-01")
    assert code == 1
    assert [row["pipe_code"] for row in payload] == ["P1"]  # type: ignore[union-attr]
    payload = cli_ok(
        "inspection",
        "add",
        "I1",
        "--pipe",
        "P1",
        "--inspected-on",
        "2026-01-01",
        "--method",
        "cctv",
        "--condition-grade",
        "4",
        "--inspector",
        "sam",
        "--defects",
        "Root ingress",
    )
    assert payload["next_due_on"] == "2026-07-02"  # type: ignore[index]
    payload = cli_ok("inspection", "list", "--pipe", "P1")
    assert [row["code"] for row in payload] == ["I1"]  # type: ignore[union-attr]
    code, payload = cli("inspection", "condition", "--catchment", "NE")
    assert code == 1
    assert payload["poor_condition_pipes"] == 1  # type: ignore[index]


def test_overflow_cli_round_trip(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    _seed_network(cli_ok)
    payload = cli_ok(
        "overflow",
        "add",
        "CSO1",
        "--catchment",
        "NE",
        "--started-at",
        "2026-03-01T02:00:00Z",
        "--cause",
        "heavy_rainfall",
        "--estimated-volume-m3",
        "120",
        "--manhole",
        "MH1",
        "--receiving-water",
        "River North",
    )
    assert payload["status"] == "open"  # type: ignore[index]
    code, payload = cli("overflow", "summary", "--catchment", "NE")
    assert code == 1
    assert payload["open_events"] == 1  # type: ignore[index]
    payload = cli_ok(
        "overflow",
        "transition",
        "CSO1",
        "closed",
        "--ended-at",
        "2026-03-01T05:30:00Z",
        "--estimated-volume-m3",
        "145.5",
    )
    assert payload["duration_hours"] == 3.5  # type: ignore[index]
    payload = cli_ok("overflow", "list", "--status", "closed")
    assert [row["code"] for row in payload] == ["CSO1"]  # type: ignore[union-attr]


def test_report_network_cli(cli_ok: Callable[..., object]) -> None:
    _seed_network(cli_ok)
    payload = cli_ok("report", "network")
    assert payload["counts"]["catchments"] == 1  # type: ignore[index]
    assert payload["counts"]["manholes"] == 2  # type: ignore[index]


def test_overflow_compliance_cli(
    cli: Callable[..., tuple[int, object]], cli_ok: Callable[..., object]
) -> None:
    _seed_network(cli_ok)
    code, payload = cli("overflow", "compliance", "--catchment", "NE")
    assert code == 0
    assert isinstance(payload, dict)
    assert payload["assessment"] == "green"
    code, payload = cli("overflow", "network-compliance")
    assert code == 0
    assert isinstance(payload, dict)
    assert payload["catchments"] == 1
