"""Effluent reuse CLI: exits, JSON payloads, refusals."""

from __future__ import annotations

from tests.conftest import CliRunner


def _seed(cli_ok: CliRunner) -> None:
    cli_ok(
        "reuse",
        "tier-add",
        "IRR2",
        "--plant",
        "NORTH",
        "--name",
        "Standard",
        "--use-kind",
        "irrigation",
        "--quality-rank",
        "2",
    )
    cli_ok("reuse", "tier-limit", "IRR2", "--parameter", "bod5", "--limit-value", "30")
    cli_ok(
        "reuse",
        "scheme-add",
        "FARM",
        "--plant",
        "NORTH",
        "--tier",
        "IRR2",
        "--name",
        "Farm supply",
        "--customer",
        "Green Farm",
        "--contracted-demand-m3d",
        "500",
        "--price-per-m3",
        "0.20",
    )


def test_reuse_cli(cli_ok: CliRunner, cli: CliRunner) -> None:
    _seed(cli_ok)
    code, assessed = cli(
        "reuse",
        "assess",
        "A1",
        "--scheme",
        "FARM",
        "--assessed-on",
        "2026-03-01",
        "--supplied-m3",
        "450",
        "--result",
        "bod5=8",
    )
    assert code == 1
    assert assessed["verdict"] == "compliant"
    assert assessed["problems"] == ["supply_shortfall"]
    assert cli_ok("reuse", "assessments", "--scheme", "FARM")[0]["code"] == "A1"
    assert cli_ok("reuse", "tier-show", "IRR2")["limits"][0]["limit_value"] == 30.0
    assert cli_ok("reuse", "scheme-show", "FARM")["latest_verdict"] == "compliant"
    advice = cli_ok("reuse", "recommend", "--scheme", "FARM")
    assert advice["action"] == "stay"
    code, incident = cli(
        "reuse",
        "incident-add",
        "I1",
        "--scheme",
        "FARM",
        "--opened-on",
        "2026-03-05",
        "--severity",
        "major",
        "--kind",
        "quality",
        "--description",
        "Spike",
        "--hold",
    )
    assert code == 1
    assert incident["scheme_held"] is True
    code, summary = cli(
        "reuse", "summary", "--plant", "NORTH", "--since", "2026-03-01", "--until", "2026-03-31"
    )
    assert code == 1
    assert summary["on_hold_schemes"] == 1
    for result in ("bod5", "bod5=wet", "bod5=8"):
        code, payload = cli(
            "reuse",
            "assess",
            "A2",
            "--scheme",
            "FARM",
            "--assessed-on",
            "2026-03-06",
            "--supplied-m3",
            "10",
            "--result",
            result,
            "--result",
            "bod5=9",
        )
        assert code == 2
        assert payload["error"] == "invalid_input"
