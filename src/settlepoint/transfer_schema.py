"""Declared shape of a Settlepoint export bundle.

Checked with jsonschema before any row is applied. Table and
column names stay with the explicit checks in
``transfer_import.import_bundle`` (they come from the live schema); this
schema pins the envelope and the table/row/cell structure. Cell
values are scalars only, matching what SQLite columns can hold.
"""

from __future__ import annotations

from typing import Any

from jsonschema import Draft202012Validator

from settlepoint.errors import invalid

EXPORT_FORMAT = "settlepoint-export"
EXPORT_VERSION = 1

EXPORT_BUNDLE_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Settlepoint export bundle",
    "type": "object",
    "additionalProperties": False,
    "required": ["format", "format_version", "data"],
    "properties": {
        "format": {"const": EXPORT_FORMAT},
        "format_version": {"type": "integer", "minimum": 1},
        "app_version": {"type": "string"},
        "schema_version": {"type": "integer", "minimum": 0},
        "exported_at": {"type": "string"},
        "data": {
            "type": "object",
            "additionalProperties": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": {"type": ["string", "number", "boolean", "null"]},
                },
            },
        },
    },
}
Draft202012Validator.check_schema(EXPORT_BUNDLE_SCHEMA)
_BUNDLE_VALIDATOR = Draft202012Validator(EXPORT_BUNDLE_SCHEMA)


def validate_bundle_schema(bundle: dict[str, Any]) -> None:
    """Refuse a bundle that does not match the declared shape."""
    errors = sorted(
        _BUNDLE_VALIDATOR.iter_errors(bundle),
        key=lambda error: [str(part) for part in error.absolute_path],
    )
    if not errors:
        return
    first = errors[0]
    location = ".".join(str(part) for part in first.absolute_path) or "bundle"
    # Build the message from the location and failed check only; the
    # library message embeds the offending value, which can be a whole
    # table of operational data.
    raise invalid(
        "bundle", f"does not match export schema at {location}: failed {first.validator!r} check"
    )
