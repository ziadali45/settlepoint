"""Sludge and energy CLI behaviour through the real entry point."""

from __future__ import annotations

from collections.abc import Callable

from tests.conftest import CliRunner
from tests.conftest import cli_command as _run
from tests.conftest import cli_ok_command as _ok

_SLUDGE = (
    "sludge add SB1 --plant NORTH --produced-on 2026-03-01 --wet-tonnes 40 --dry-solids-pct 25"
)
_METER = "energy meter-add ELEC1 --plant NORTH 'Main incomer' --kind electricity --tariff 0.125"


def _consent(expires: str) -> str:
    return (
        "consent add TE1 --customer ACME --plant NORTH --issued-on 2026-01-01"
        f" --expires-on {expires} --max-daily-flow-m3 500"
    )


def test_sludge_cli_round_trip(cli_ok: Callable[..., object]) -> None:
    payload = _ok(cli_ok, _SLUDGE)
    assert payload["dry_tonnes"] == 10.0
    payload = _ok(
        cli_ok,
        "sludge transition SB1 disposed --disposal-route land_application"
        " --disposed-on 2026-03-20 --contractor AgriSpread --cost 450.00",
    )
    assert payload["cost_cents"] == 45000  # type: ignore[index]
    payload = cli_ok("sludge", "list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["SB1"]  # type: ignore[union-attr]
    payload = cli_ok("sludge", "show", "SB1")
    assert payload["status"] == "disposed"  # type: ignore[index]
    payload = cli_ok("sludge", "summary", "--plant", "NORTH")
    assert payload["cost_per_dry_tonne_cents"] == 4500  # type: ignore[index]


def test_energy_meter_cli(cli_ok: Callable[..., object]) -> None:
    payload = _ok(cli_ok, _METER)
    assert payload["unit"] == "kWh"
    assert payload["tariff_usd_per_unit"] == 0.125
    payload = cli_ok("energy", "meter-list", "--plant", "NORTH")
    assert [row["code"] for row in payload] == ["ELEC1"]  # type: ignore[union-attr]


def test_energy_readings_and_summary_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    _ok(cli_ok, _METER)
    payload = cli_ok("energy", "record", "--meter", "ELEC1", "2026-03-01", "12000")
    assert payload["cost_cents"] == 150000  # type: ignore[index]
    cli_ok("flow", "record", "--plant", "NORTH", "2026-03-01", "40000")
    payload = cli_ok("energy", "readings", "--meter", "ELEC1")
    assert len(payload) == 1  # type: ignore[arg-type]
    payload = _ok(cli_ok, "energy summary --plant NORTH --since 2026-03-01 --until 2026-03-01")
    assert payload["kwh_per_m3"] == 0.3
    # Missing flow days make the summary a partial answer.
    code, payload = _run(cli, "energy summary --plant NORTH --since 2026-03-01 --until 2026-03-31")
    assert code == 1
    assert payload["partial"] is True  # type: ignore[index]


def test_consent_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok("customer", "add", "ACME", "Acme Foods")
    payload = _ok(cli_ok, _consent("2028-12-31"))
    assert payload["status"] == "active"
    cli_ok("consent", "limit-add", "TE1", "cod", "1000", "mg/L")
    payload = cli_ok("consent", "limits", "TE1")
    assert payload[0]["parameter"] == "cod"  # type: ignore[index]
    code, payload = cli("consent", "discharge", "TE1", "2026-03-01", "610")
    assert code == 1
    assert payload["over_limit"] is True  # type: ignore[index]
    cli_ok("consent", "result-add", "TE1", "2026-03-01", "cod", "1400", "mg/L")
    code, payload = cli("consent", "compliance", "TE1")
    assert code == 1
    assert payload["violation_count"] == 1  # type: ignore[index]
    payload = cli_ok("consent", "list", "--customer", "ACME")
    assert payload[0]["code"] == "TE1"  # type: ignore[index]
    payload = cli_ok("consent", "show", "TE1")
    assert payload["customer_code"] == "ACME"  # type: ignore[index]
    code, payload = cli("consent", "discharges", "TE1")
    assert code == 1
    payload = cli_ok("consent", "status", "TE1", "suspended")
    assert payload["status"] == "suspended"  # type: ignore[index]


def test_manifest_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    _ok(cli_ok, _SLUDGE)
    payload = _ok(
        cli_ok, "manifest add MAN1 --batch SB1 --carrier 'Haul Co' --destination Landfill"
    )
    assert payload["status"] == "prepared"
    cli_ok("manifest", "transition", "MAN1", "in_transit", "--at", "2026-03-02T08:00:00Z")
    code, payload = _run(
        cli, "manifest transition MAN1 delivered --at 2026-03-02T12:00:00Z --received-wet-tonnes 37"
    )
    assert code == 1  # -7.5% variance exceeds the 5% threshold
    assert payload["variance_pct"] == -7.5  # type: ignore[index]
    payload = cli_ok("manifest", "list", "--batch", "SB1")
    assert payload[0]["code"] == "MAN1"  # type: ignore[index]
    code, payload = cli("manifest", "summary", "--plant", "NORTH")
    assert code == 1
    assert payload["delivered_variance_pct"] == -7.5  # type: ignore[index]


def test_energy_tariff_and_balance_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    _ok(cli_ok, _METER)
    _ok(
        cli_ok,
        "energy tariff-add TP1 --meter ELEC1 --starts-on 2026-04-01"
        " --ends-on 2026-04-30 --tariff 0.20",
    )
    payload = cli_ok("energy", "tariffs", "--meter", "ELEC1")
    assert payload[0]["tariff_usd_per_unit"] == 0.2  # type: ignore[index]
    payload = cli_ok("energy", "record", "--meter", "ELEC1", "2026-04-15", "1000")
    assert payload["cost_cents"] == 20000  # type: ignore[index]
    payload = _ok(cli_ok, "energy balance --plant NORTH --since 2026-04-01 --until 2026-04-30")
    assert payload["import_kwh"] == 1000.0
    assert payload["self_sufficiency_pct"] == 0.0


def test_consent_charging_cli(cli: CliRunner, cli_ok: Callable[..., object]) -> None:
    cli_ok("customer", "add", "ACME", "Acme Foods")
    _ok(cli_ok, _consent("2026-12-31"))
    _ok(
        cli_ok,
        "consent tariff-set TE1 --fixed 100.00 --reception-per-m3 0.20 --volume-per-m3 0.30"
        " --bod-per-kg 1.50 --ss-per-kg 1.00 --exceedance-surcharge-pct 25",
    )
    cli_ok("consent", "discharge", "TE1", "2026-03-01", "400")
    code, payload = _run(cli, "consent charge-estimate TE1 --since 2026-03-01 --until 2026-03-31")
    assert code == 1  # unsampled strength is assumed, so partial
    assert isinstance(payload, dict)
    assert payload["bod_assumed"] is True
    code, payload = _run(
        cli, "consent charge-create CH1 --consent TE1 --since 2026-03-01 --until 2026-03-31"
    )
    assert code == 1
    payload = cli_ok("consent", "charge-invoice", "CH1", "--invoice", "INV1")
    assert payload["status"] == "invoiced"  # type: ignore[index]
    payload = cli_ok("consent", "charge-summary", "--customer", "ACME")
    assert payload["invoiced_cents"] > 0  # type: ignore[index]
    payload = cli_ok("consent", "tariff", "TE1")
    assert payload["fixed_cents"] == 10000  # type: ignore[index]
    payload = cli_ok("consent", "charges", "--consent", "TE1")
    assert payload[0]["code"] == "CH1"  # type: ignore[index]
