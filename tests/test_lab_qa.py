"""Laboratory QA: acceptance bands and pass-rate summary."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from settlepoint import lab_qa
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR, CliRunner


@pytest.fixture()
def seeded(store: Store, plant: dict[str, object]) -> None:
    lab_qa.record_check(store, ACTOR, "Q1", "NORTH", "bod5", "duplicate", "2026-03-01", 20.0, 22.0)
    lab_qa.record_check(store, ACTOR, "Q2", "NORTH", "bod5", "duplicate", "2026-03-02", 20.0, 30.0)
    lab_qa.record_check(store, ACTOR, "Q3", "NORTH", "ammonia_n", "spike", "2026-03-03", 10.0, 9.0)
    lab_qa.record_check(store, ACTOR, "Q4", "NORTH", "ammonia_n", "spike", "2026-03-04", 10.0, 7.0)
    lab_qa.record_check(store, ACTOR, "Q5", "NORTH", "bod5", "blank", "2026-03-05", 2.0, 0.1)
    lab_qa.record_check(store, ACTOR, "Q6", "NORTH", "cod", "standard", "2026-03-06", 100.0, 118.0)


def test_acceptance_bands() -> None:
    duplicate = lab_qa.evaluate("duplicate", 20.0, 22.0)
    assert duplicate["metric"] == "rpd_pct"
    assert duplicate["metric_value"] == 9.52
    assert duplicate["passed"] is True
    assert lab_qa.evaluate("duplicate", 20.0, 30.0)["passed"] is False
    spike = lab_qa.evaluate("spike", 10.0, 9.0)
    assert spike["metric_value"] == 90.0
    assert spike["passed"] is True
    assert lab_qa.evaluate("spike", 10.0, 12.5)["passed"] is False
    assert lab_qa.evaluate("blank", 2.0, 0.2)["passed"] is True
    assert lab_qa.evaluate("blank", 2.0, 0.21)["passed"] is False
    with pytest.raises(DomainError, match="positive"):
        lab_qa.evaluate("spike", 0.0, 1.0)


def test_record_and_list(store: Store, seeded: None) -> None:
    check = lab_qa.get_check(store, "Q2")
    assert check["passed"] is False
    assert check["unit"] == "mg/L"
    assert len(lab_qa.list_checks(store, "NORTH")) == 6
    failures = lab_qa.list_checks(store, "NORTH", failures_only=True)
    assert [row["code"] for row in failures] == ["Q4", "Q2"]
    assert len(lab_qa.list_checks(store, kind="spike")) == 2
    with pytest.raises(DomainError):
        lab_qa.record_check(store, ACTOR, "Q1", "NORTH", "bod5", "blank", "2026-03-07", 2.0, 0.0)
    with pytest.raises(DomainError):
        lab_qa.record_check(
            store, ACTOR, "Q7", "NORTH", "unobtanium", "blank", "2026-03-07", 2.0, 0.0
        )


def test_qa_summary(store: Store, seeded: None) -> None:
    summary = lab_qa.qa_summary(store, "NORTH")
    assert summary["checks"] == 6
    assert summary["passed"] == 4
    assert summary["failed"] == 2
    assert summary["pass_rate_pct"] == 66.7
    by_kind = {row["kind"]: row for row in summary["by_kind"]}
    assert by_kind["duplicate"]["pass_rate_pct"] == 50.0
    assert by_kind["blank"]["pass_rate_pct"] == 100.0
    by_parameter = {row["parameter"]: row for row in summary["by_parameter"]}
    assert by_parameter["ammonia_n"]["checks"] == 2
    assert [row["code"] for row in summary["failures"]] == ["Q2", "Q4"]
    assert lab_qa.qa_summary(store, "NORTH", "2027-01-01")["partial"] is True


def test_lab_qa_cli(cli_ok: Callable[..., object], cli: CliRunner) -> None:
    added = cli_ok(
        "sample",
        "qa-add",
        "Q1",
        "--plant",
        "NORTH",
        "--parameter",
        "bod5",
        "--kind",
        "duplicate",
        "--checked-on",
        "2026-03-01",
        "--expected",
        "20",
        "--measured",
        "21",
    )
    assert added["passed"] is True  # type: ignore[index]
    failed_code, failed_payload = cli(
        "sample",
        "qa-add",
        "Q2",
        "--plant",
        "NORTH",
        "--parameter",
        "bod5",
        "--kind",
        "spike",
        "--checked-on",
        "2026-03-02",
        "--expected",
        "10",
        "--measured",
        "5",
    )
    assert failed_code == 1
    assert failed_payload["passed"] is False
    summary_code, summary = cli("sample", "qa-summary", "--plant", "NORTH")
    assert summary_code == 1
    assert summary["failed"] == 1
