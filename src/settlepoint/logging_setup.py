"""Structured logging configuration, backed by structlog.

Logs go to stderr, never stdout, so ``--json`` output stays a single
clean document. The default format is one JSON object per line with a
stable field set (timestamp, level, logger, message, plus any structured
fields the caller attached); ``text`` is available for interactive use.

Rendering runs through a structlog processor chain bridged onto the
standard-library logger via ``structlog.stdlib.ProcessorFormatter``, so
callers keep the familiar ``logging`` API (including ``extra=`` fields)
while structlog owns timestamping, level/logger annotation and the JSON
renderer. Only the whitelisted structured fields below are rendered, so
an accidental ``extra=`` value cannot leak into log output.

Configuration is injected: the CLI reads the environment once and passes
values in, the domain layer never reads the environment itself.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
from typing import Any, TextIO

import structlog
from structlog.stdlib import ExtraAdder, ProcessorFormatter, add_log_level, add_logger_name

from settlepoint.errors import invalid

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
LOG_FORMATS = ("json", "text")
ENV_LOG_LEVEL = "SETTLEPOINT_LOG_LEVEL"
ENV_LOG_FORMAT = "SETTLEPOINT_LOG_FORMAT"
ENV_DB = "SETTLEPOINT_DB"

# Attributes a caller may attach via ``extra=`` and have rendered in JSON.
_STRUCTURED_FIELDS = ("command", "handler", "exit_code", "error_code", "duration_ms")
_BASE_FIELDS = ("timestamp", "level", "logger", "message", "exception")


@dataclass(frozen=True)
class LogConfig:
    level: str = "WARNING"
    format: str = "json"

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> LogConfig:
        level = env.get(ENV_LOG_LEVEL, "WARNING").strip().upper()
        if level not in LOG_LEVELS:
            raise invalid(ENV_LOG_LEVEL, f"must be one of {', '.join(LOG_LEVELS)}")
        log_format = env.get(ENV_LOG_FORMAT, "json").strip().lower()
        if log_format not in LOG_FORMATS:
            raise invalid(ENV_LOG_FORMAT, f"must be one of {', '.join(LOG_FORMATS)}")
        return cls(level=level, format=log_format)

    def with_level(self, level: str | None) -> LogConfig:
        if level is None:
            return self
        normalised = level.strip().upper()
        if normalised not in LOG_LEVELS:
            raise invalid("log_level", f"must be one of {', '.join(LOG_LEVELS)}")
        return LogConfig(level=normalised, format=self.format)


def _normalise_event(
    _logger: object, _method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """Map structlog's event dict onto the stable output field set."""
    event_dict["message"] = event_dict.pop("event", "")
    level = event_dict.get("level")
    if isinstance(level, str):
        event_dict["level"] = level.upper()
    exc_info = event_dict.pop("exc_info", None)
    if isinstance(exc_info, tuple) and len(exc_info) > 1 and exc_info[1] is not None:
        # Type name only: messages can carry argument values.
        event_dict["exception"] = type(exc_info[1]).__name__
    allowed = _BASE_FIELDS + _STRUCTURED_FIELDS
    return {key: value for key, value in event_dict.items() if key in allowed}


def _render_text(_logger: object, _method_name: str, event_dict: MutableMapping[str, Any]) -> str:
    return f"{event_dict['level']} {event_dict['logger']}: {event_dict['message']}"


def _formatter(log_format: str) -> ProcessorFormatter:
    pre_chain: list[structlog.typing.Processor] = [
        ExtraAdder(),
        add_logger_name,
        add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
        structlog.stdlib.PositionalArgumentsFormatter(),
    ]
    if log_format == "json":
        processor: structlog.typing.Processor = structlog.processors.JSONRenderer(sort_keys=True)
    else:
        processor = _render_text
    return ProcessorFormatter(
        foreign_pre_chain=pre_chain,
        processors=[ProcessorFormatter.remove_processors_meta, _normalise_event, processor],
    )


def configure_logging(config: LogConfig, stream: TextIO | None = None) -> logging.Logger:
    """Configure the ``settlepoint`` logger; safe to call repeatedly."""
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="timestamp"),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    logger = logging.getLogger("settlepoint")
    logger.setLevel(config.level)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.setFormatter(_formatter(config.format))
    logger.addHandler(handler)
    return logger


def get_logger(name: str = "settlepoint") -> logging.Logger:
    return logging.getLogger(name)
