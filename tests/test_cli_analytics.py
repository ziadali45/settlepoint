"""CLI surface for analytical commands: exit codes carry the verdict."""

from __future__ import annotations

from collections.abc import Callable


def test_storm_cli_round_trip(cli: Callable[..., tuple[int, object]]) -> None:
    code, payload = cli(
        "storm",
        "add",
        "ST1",
        "--plant",
        "NORTH",
        "March deluge",
        "--started-at",
        "2026-03-01T00:00:00Z",
        "--ended-at",
        "2026-03-01T12:00:00Z",
        "--rainfall-mm",
        "30",
        "--peak-flow-m3d",
        "51000",
    )
    assert code == 0
    assert isinstance(payload, dict)
    assert payload["intensity_class"] == "moderate"
    code, payload = cli("storm", "report", "ST1")
    assert code == 1  # exceeded design flow, even with no spills recorded
    assert isinstance(payload, dict)
    assert payload["spill_free"] is True
    code, payload = cli("storm", "transition", "ST1", "reviewed")
    assert code == 0
    code, payload = cli(
        "storm", "season", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert code == 0
    assert isinstance(payload, dict)
    assert payload["storms"] == 1
    code, payload = cli("storm", "list", "--plant", "NORTH", "--status", "reviewed")
    assert code == 0
    assert isinstance(payload, list)
    assert [row["code"] for row in payload] == ["ST1"]
    code, _ = cli("storm", "show", "MISSING")
    assert code == 2


def test_spc_cli_round_trip(cli: Callable[..., tuple[int, object]]) -> None:
    for day, value in enumerate([10, 11, 9, 10, 11, 9, 10, 11, 9, 10], start=1):
        code, _ = cli(
            "sample",
            "add",
            f"S{day}",
            "--plant",
            "NORTH",
            "--point",
            "effluent",
            "--sampled-at",
            f"2026-03-{day:02d}T08:00:00Z",
            "--sampler",
            "sam",
        )
        assert code == 0
        code, _ = cli("sample", "result-add", f"S{day}", "bod5", str(value), "mg/L")
        assert code == 0
    code, payload = cli(
        "spc",
        "baseline-set",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--parameter",
        "bod5",
        "--since",
        "2026-03-01",
        "--until",
        "2026-03-10",
    )
    assert code == 0
    assert isinstance(payload, dict)
    assert payload["sample_count"] == 10
    code, payload = cli(
        "spc",
        "chart",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--parameter",
        "bod5",
        "--against-baseline",
    )
    assert code == 0
    assert isinstance(payload, dict)
    assert payload["in_control"] is True
    code, payload = cli(
        "spc",
        "capability",
        "--plant",
        "NORTH",
        "--point",
        "effluent",
        "--parameter",
        "bod5",
        "--upper-limit",
        "25",
    )
    assert code == 0
    assert isinstance(payload, dict)
    assert payload["capable"] is True
    code, payload = cli("spc", "baselines", "--plant", "NORTH")
    assert code == 0
    assert isinstance(payload, list)
    assert len(payload) == 1


def test_hydraulics_cli(cli: Callable[..., tuple[int, object]]) -> None:
    code, _ = cli(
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
    assert code == 0
    for code_name, depth, cover, invert in (
        ("MH1", "3.2", "52.4", "49.2"),
        ("MH2", "3.4", "51.8", "48.4"),
    ):
        code, _ = cli(
            "manhole",
            "add",
            code_name,
            "--catchment",
            "NE",
            "--depth-m",
            depth,
            "--cover-level-m",
            cover,
            "--invert-level-m",
            invert,
        )
        assert code == 0
    code, _ = cli(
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
    assert code == 0
    code, payload = cli("hydraulics", "pipe", "P1")
    assert code == 0
    assert isinstance(payload, dict)
    assert payload["gradient_pct"] == 1.0
    code, payload = cli("hydraulics", "catchment", "NE")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["surcharged_at_peak_dwf"] is True
    code, payload = cli("hydraulics", "headroom", "--plant", "NORTH")
    assert code == 0
    assert isinstance(payload, dict)
    assert payload["basis"] == "population_estimate"


def test_loads_report_cli(cli: Callable[..., tuple[int, object]]) -> None:
    code, payload = cli("loads", "report", "--plant", "NORTH", "--parameter", "bod5")
    assert code == 1
    assert isinstance(payload, dict)
    assert payload["partial"] is True
