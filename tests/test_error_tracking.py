"""Opt-in Sentry error tracking: gating, capture, CLI wiring.

No network: capture runs against a fake in-memory transport, and the
gating tests monkeypatch the SDK entry point.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import sentry_sdk
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport

from settlepoint import cli, error_tracking
from settlepoint.errors import DomainError

DSN = "https://public@example.com/1"


class FakeTransport(Transport):
    def __init__(self) -> None:
        self.envelopes: list[Envelope] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        self.envelopes.append(envelope)


@pytest.fixture(autouse=True)
def _reset_tracking() -> Iterator[None]:
    yield
    error_tracking.shutdown_error_tracking()


def test_no_dsn_means_no_init_and_no_capture(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kwargs: calls.append(kwargs))
    assert error_tracking.init_error_tracking({}) is False
    assert error_tracking.init_error_tracking({"SETTLEPOINT_SENTRY_DSN": "  "}) is False
    assert calls == []
    assert error_tracking.capture_exception(ValueError("boom")) is False


def test_invalid_dsn_is_a_config_error() -> None:
    with pytest.raises(DomainError) as excinfo:
        error_tracking.init_error_tracking({"SETTLEPOINT_SENTRY_DSN": "not a dsn"})
    assert excinfo.value.code == "invalid_input"
    assert error_tracking.capture_exception(ValueError("boom")) is False


def test_capture_sends_exception_without_frame_variables() -> None:
    transport = FakeTransport()
    env = {"SETTLEPOINT_SENTRY_DSN": DSN}
    assert error_tracking.init_error_tracking(env, transport=transport) is True
    secret = "frame-local-secret"
    try:
        raise ValueError("boom")
    except ValueError as exc:
        assert error_tracking.capture_exception(exc) is True
    assert len(transport.envelopes) == 1
    payload = transport.envelopes[0].items[0].payload.json
    assert payload is not None
    assert payload["exception"]["values"][0]["type"] == "ValueError"
    assert payload["release"].startswith("settlepoint@")
    assert secret not in str(payload)
    error_tracking.shutdown_error_tracking()
    assert error_tracking.capture_exception(ValueError("later")) is False


def test_cli_captures_unhandled_and_reraises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[BaseException] = []
    monkeypatch.setattr(cli, "capture_exception", lambda exc: captured.append(exc) or True)

    def crash(store: object, args: object) -> tuple[dict[str, Any], int]:
        raise RuntimeError("unexpected")

    monkeypatch.setitem(cli.HANDLERS, "health", crash)
    with pytest.raises(RuntimeError, match="unexpected"):
        cli.main(["--db", str(tmp_path / "x.db"), "health"])
    assert len(captured) == 1
    assert isinstance(captured[0], RuntimeError)
