"""Sewer network assets: manholes and the pipes between them.

Levels are metres above a shared datum. A manhole's recorded depth
must agree with its cover and invert levels: a mismatch means one of
the three numbers was mis-surveyed, and pipe gradients computed from
bad levels would mislead every later decision, so it is refused.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import duplicate, invalid, invalid_transition, not_found
from settlepoint.network import get_catchment
from settlepoint.store import Store, require_actor

_MANHOLE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "operational": ("blocked", "damaged", "sealed"),
    "blocked": ("operational", "damaged", "sealed"),
    "damaged": ("operational", "sealed"),
    "sealed": ("operational",),
}

# Survey tolerance between recorded depth and cover-minus-invert.
DEPTH_TOLERANCE_M = 0.5

_MANHOLE_SELECT = (
    "SELECT m.*, "
    "(SELECT COUNT(*) FROM pipe_segments p WHERE p.upstream_manhole_code = m.code) "
    " AS outgoing_pipes, "
    "(SELECT COUNT(*) FROM pipe_segments p WHERE p.downstream_manhole_code = m.code) "
    " AS incoming_pipes "
    "FROM manholes m"
)


def create_manhole(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    depth_m: float,
    cover_level_m: float,
    invert_level_m: float,
    location: str = "",
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    depth = specs.require_positive(depth_m, "depth_m")
    cover = specs.require_non_negative(cover_level_m, "cover_level_m")
    invert = specs.require_non_negative(invert_level_m, "invert_level_m")
    if cover <= invert:
        raise invalid("cover_level_m", "must be above invert_level_m")
    if abs((cover - invert) - depth) > DEPTH_TOLERANCE_M:
        raise invalid(
            "depth_m",
            f"disagrees with cover-invert ({cover - invert:.2f} m) by more than "
            f"{DEPTH_TOLERANCE_M} m",
        )
    location = location.strip()
    if len(location) > 500:
        raise invalid("location", "must be at most 500 characters")
    with store.transaction():
        catchment = get_catchment(store, catchment_code)
        if store.exists("manholes", code):
            raise duplicate("manhole", code)
        store.execute(
            "INSERT INTO manholes"
            " (code, catchment_code, location, depth_m, cover_level_m, invert_level_m,"
            "  status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, 'operational', ?)",
            (
                code,
                catchment["code"],
                location,
                depth,
                cover,
                invert,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "manhole", code, f"catchment={catchment['code']}")
    return get_manhole(store, code)


def get_manhole(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one(_MANHOLE_SELECT + " WHERE m.code = ?", (code,))
    if row is None:
        raise not_found("manhole", code)
    row["computed_depth_m"] = round(float(row["cover_level_m"]) - float(row["invert_level_m"]), 3)
    return row


def list_manholes(
    store: Store, catchment_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.MANHOLE_STATUSES, "status")
    catchment = specs.require_code(catchment_code, "catchment") if catchment_code else None
    return store.query_all(
        _MANHOLE_SELECT
        + " WHERE (? IS NULL OR m.catchment_code = ?) AND (? IS NULL OR m.status = ?)"
        " ORDER BY m.catchment_code, m.code",
        (catchment, catchment, status, status),
    )


def set_manhole_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.MANHOLE_STATUSES, "status")
    with store.transaction():
        manhole = get_manhole(store, code)
        current = str(manhole["status"])
        if status != current and status not in _MANHOLE_TRANSITIONS[current]:
            raise invalid_transition("manhole", current, status)
        store.execute("UPDATE manholes SET status = ? WHERE code = ?", (status, manhole["code"]))
        store.audit(actor, "status", "manhole", str(manhole["code"]), f"{current}->{status}")
    return get_manhole(store, code)
