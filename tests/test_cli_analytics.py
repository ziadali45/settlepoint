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
