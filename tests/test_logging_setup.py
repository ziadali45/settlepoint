"""Structured logging: JSON shape, config validation, reconfiguration."""

from __future__ import annotations

import io
import json
import logging

import pytest

from settlepoint.errors import DomainError
from settlepoint.logging_setup import LogConfig, configure_logging


def test_json_formatter_emits_structured_fields() -> None:
    stream = io.StringIO()
    logger = configure_logging(LogConfig(level="INFO", format="json"), stream)
    logger.info("command finished", extra={"command": "plant list", "exit_code": 0})
    payload = json.loads(stream.getvalue())
    assert payload["level"] == "INFO"
    assert payload["logger"] == "settlepoint"
    assert payload["message"] == "command finished"
    assert payload["command"] == "plant list"
    assert payload["exit_code"] == 0
    assert payload["timestamp"].endswith("Z")


def test_json_formatter_filters_unlisted_fields_and_exceptions() -> None:
    stream = io.StringIO()
    logger = configure_logging(LogConfig(level="INFO", format="json"), stream)
    logger.info("started", extra={"handler": "plant list", "actor": "alice"})
    try:
        raise ValueError("sensitive detail")
    except ValueError:
        logger.error("failed", exc_info=True)
    started, failed = (json.loads(line) for line in stream.getvalue().splitlines())
    assert started["handler"] == "plant list"
    assert "actor" not in started
    assert failed["exception"] == "ValueError"
    assert "sensitive detail" not in stream.getvalue()


def test_text_format_is_human_readable() -> None:
    stream = io.StringIO()
    logger = configure_logging(LogConfig(level="INFO", format="text"), stream)
    logger.warning("careful")
    assert stream.getvalue() == "WARNING settlepoint: careful\n"


def test_level_filters_below_threshold() -> None:
    stream = io.StringIO()
    logger = configure_logging(LogConfig(level="ERROR", format="json"), stream)
    logger.info("quiet")
    logger.error("loud", extra={"error_code": "not_found"})
    lines = stream.getvalue().strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["error_code"] == "not_found"


def test_config_from_env_defaults_and_overrides() -> None:
    assert LogConfig.from_env({}) == LogConfig(level="WARNING", format="json")
    config = LogConfig.from_env(
        {"SETTLEPOINT_LOG_LEVEL": "debug", "SETTLEPOINT_LOG_FORMAT": "TEXT"}
    )
    assert config == LogConfig(level="DEBUG", format="text")


def test_config_from_env_rejects_bad_values() -> None:
    with pytest.raises(DomainError) as excinfo:
        LogConfig.from_env({"SETTLEPOINT_LOG_LEVEL": "chatty"})
    assert excinfo.value.code == "invalid_input"
    with pytest.raises(DomainError):
        LogConfig.from_env({"SETTLEPOINT_LOG_FORMAT": "xml"})


def test_with_level_validates_and_preserves_format() -> None:
    config = LogConfig(level="WARNING", format="text").with_level("info")
    assert config == LogConfig(level="INFO", format="text")
    assert LogConfig().with_level(None) == LogConfig()
    with pytest.raises(DomainError):
        LogConfig().with_level("verbose")


def test_reconfigure_replaces_handlers() -> None:
    first, second = io.StringIO(), io.StringIO()
    configure_logging(LogConfig(level="INFO"), first)
    logger = configure_logging(LogConfig(level="INFO"), second)
    logger.info("only here")
    assert first.getvalue() == ""
    assert "only here" in second.getvalue()
    assert len(logging.getLogger("settlepoint").handlers) == 1
