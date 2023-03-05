"""Structured logging configuration.

Logs go to stderr, never stdout, so ``--json`` output stays a single
clean document. The default format is one JSON object per line with a
stable field set (timestamp, level, logger, message, plus any structured
fields the caller attached); ``text`` is available for interactive use.

Configuration is injected: the CLI reads the environment once and passes
values in, the domain layer never reads the environment itself.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TextIO

from settlepoint.errors import invalid

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
LOG_FORMATS = ("json", "text")
ENV_LOG_LEVEL = "SETTLEPOINT_LOG_LEVEL"
ENV_LOG_FORMAT = "SETTLEPOINT_LOG_FORMAT"
ENV_DB = "SETTLEPOINT_DB"

# Attributes a caller may attach via ``extra=`` and have rendered in JSON.
_STRUCTURED_FIELDS = ("command", "handler", "exit_code", "error_code", "duration_ms")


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


class JsonFormatter(logging.Formatter):
    """One JSON object per record; structured fields pass through."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc)
            .isoformat()
            .replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in _STRUCTURED_FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if record.exc_info and record.exc_info[1] is not None:
            payload["exception"] = type(record.exc_info[1]).__name__
        return json.dumps(payload, sort_keys=True)


def configure_logging(config: LogConfig, stream: TextIO | None = None) -> logging.Logger:
    """Configure the ``settlepoint`` logger; safe to call repeatedly."""
    logger = logging.getLogger("settlepoint")
    logger.setLevel(config.level)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    if config.format == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    logger.addHandler(handler)
    return logger


def get_logger(name: str = "settlepoint") -> logging.Logger:
    return logging.getLogger(name)
