"""JSON import of a whole-database export bundle.

Import runs in one transaction with a savepoint per row: a bad row is
reported and skipped, good rows still land, and the caller sees the
partial result explicitly instead of a silent success. Rows are
inserted as stored rather than replayed through domain functions, so
the schema's CHECK and foreign-key constraints, the bundle JSON
Schema and the per-row validation are the invariant boundary for a
restore. The export side and the table order live in ``transfer``.
"""

from __future__ import annotations

from settlepoint.transfer import import_bundle, read_import

__all__ = ["import_bundle", "read_import"]
