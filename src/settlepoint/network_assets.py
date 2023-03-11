"""Sewer network assets: manholes and the pipes between them.

Levels are metres above a shared datum. A manhole's recorded depth
must agree with its cover and invert levels: a mismatch means one of
the three numbers was mis-surveyed, and pipe gradients computed from
bad levels would mislead every later decision, so it is refused.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import conflict, duplicate, invalid, invalid_transition, not_found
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


_PIPE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("out_of_service", "collapsed", "abandoned"),
    "out_of_service": ("in_service", "abandoned"),
    "collapsed": ("out_of_service", "abandoned"),
    "abandoned": (),
}

# Below this fall a gravity sewer silts up; flagged, not refused, because
# flat legacy pipes exist and operators need them visible.
MIN_GRADIENT_PCT = 0.2
MIN_DIAMETER_MM = 100
MAX_DIAMETER_MM = 3000

_PIPE_SELECT = (
    "SELECT p.*, up.invert_level_m AS upstream_invert_m, "
    "down.invert_level_m AS downstream_invert_m, "
    "(SELECT i.condition_grade FROM pipe_inspections i WHERE i.pipe_code = p.code "
    " ORDER BY i.inspected_on DESC, i.code DESC LIMIT 1) AS latest_condition_grade "
    "FROM pipe_segments p "
    "JOIN manholes up ON up.code = p.upstream_manhole_code "
    "JOIN manholes down ON down.code = p.downstream_manhole_code"
)


def _with_gradient(row: dict[str, Any]) -> dict[str, Any]:
    fall = float(row["upstream_invert_m"]) - float(row["downstream_invert_m"])
    gradient = 100.0 * fall / float(row["length_m"])
    row["fall_m"] = round(fall, 3)
    row["gradient_pct"] = round(gradient, 3)
    row["flat"] = gradient < MIN_GRADIENT_PCT
    return row


def create_pipe(
    store: Store,
    actor: str | None,
    code: str,
    upstream_manhole_code: str,
    downstream_manhole_code: str,
    diameter_mm: int,
    length_m: float,
    material: str,
    installed_on: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    material = specs.require_choice(material, specs.PIPE_MATERIALS, "material")
    length = specs.require_positive(length_m, "length_m")
    if isinstance(diameter_mm, bool) or not isinstance(diameter_mm, int):
        raise invalid("diameter_mm", "must be a whole number of millimetres")
    if not MIN_DIAMETER_MM <= diameter_mm <= MAX_DIAMETER_MM:
        raise invalid("diameter_mm", f"must be between {MIN_DIAMETER_MM} and {MAX_DIAMETER_MM} mm")
    installed = specs.parse_date(installed_on, "installed_on") if installed_on else None
    with store.transaction():
        upstream = get_manhole(store, upstream_manhole_code)
        downstream = get_manhole(store, downstream_manhole_code)
        if upstream["code"] == downstream["code"]:
            raise invalid("downstream_manhole", "must differ from the upstream manhole")
        if upstream["catchment_code"] != downstream["catchment_code"]:
            raise conflict("manholes belong to different catchments")
        if float(downstream["invert_level_m"]) >= float(upstream["invert_level_m"]):
            raise conflict("downstream invert must be below upstream invert for gravity flow")
        if store.exists("pipe_segments", code):
            raise duplicate("pipe segment", code)
        existing = store.query_one(
            "SELECT code FROM pipe_segments WHERE"
            " (upstream_manhole_code = ? AND downstream_manhole_code = ?)"
            " OR (upstream_manhole_code = ? AND downstream_manhole_code = ?)",
            (upstream["code"], downstream["code"], downstream["code"], upstream["code"]),
        )
        if existing is not None:
            raise conflict(f"manholes already connected by pipe {existing['code']}")
        store.execute(
            "INSERT INTO pipe_segments"
            " (code, catchment_code, upstream_manhole_code, downstream_manhole_code,"
            "  diameter_mm, length_m, material, status, installed_on, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'in_service', ?, ?)",
            (
                code,
                upstream["catchment_code"],
                upstream["code"],
                downstream["code"],
                diameter_mm,
                length,
                material,
                installed.isoformat() if installed else None,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(
            actor,
            "create",
            "pipe_segment",
            code,
            f"{upstream['code']}->{downstream['code']}",
        )
    return get_pipe(store, code)


def get_pipe(store: Store, code: str) -> dict[str, Any]:
    code = specs.require_code(code)
    row = store.query_one(_PIPE_SELECT + " WHERE p.code = ?", (code,))
    if row is None:
        raise not_found("pipe segment", code)
    return _with_gradient(row)


def list_pipes(
    store: Store,
    catchment_code: str | None = None,
    status: str | None = None,
    material: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None:
        status = specs.require_choice(status, specs.PIPE_STATUSES, "status")
    if material is not None:
        material = specs.require_choice(material, specs.PIPE_MATERIALS, "material")
    catchment = specs.require_code(catchment_code, "catchment") if catchment_code else None
    rows = store.query_all(
        _PIPE_SELECT + " WHERE (? IS NULL OR p.catchment_code = ?)"
        " AND (? IS NULL OR p.status = ?) AND (? IS NULL OR p.material = ?)"
        " ORDER BY p.catchment_code, p.code",
        (catchment, catchment, status, status, material, material),
    )
    return [_with_gradient(row) for row in rows]


def set_pipe_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    status = specs.require_choice(status, specs.PIPE_STATUSES, "status")
    with store.transaction():
        pipe = get_pipe(store, code)
        current = str(pipe["status"])
        if status != current and status not in _PIPE_TRANSITIONS[current]:
            raise invalid_transition("pipe segment", current, status)
        store.execute("UPDATE pipe_segments SET status = ? WHERE code = ?", (status, pipe["code"]))
        store.audit(actor, "status", "pipe_segment", str(pipe["code"]), f"{current}->{status}")
    return get_pipe(store, code)
