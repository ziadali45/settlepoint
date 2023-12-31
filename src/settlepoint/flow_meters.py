"""Flow-meter calibration, verification and drift accounting.

Every load, consent and billing number downstream of a flow
meter inherits its error. Checks compare the meter against a
reference at a stated flow; the signed error, not just pass or
fail, is kept so drift between checks can be projected and
historical totals corrected with a stated factor instead of
quietly trusted.
"""

from __future__ import annotations

from typing import Any

from settlepoint import plants, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

CHECK_KINDS = ("calibration", "verification", "zero_check")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "in_service": ("suspect", "out_of_service", "retired"),
    "suspect": ("in_service", "out_of_service", "retired"),
    "out_of_service": ("in_service", "retired"),
    "retired": (),
}


def create_meter(
    store: Store,
    actor: str | None,
    code: str,
    plant_code: str,
    name: str,
    kind: str,
    range_max_m3h: float,
    *,
    location: str = "",
    accuracy_pct: float = 2.0,
    calibration_interval_days: int = 365,
    installed_on: str | None = None,
) -> dict[str, Any]:
    actor = require_actor(actor)
    code = specs.require_code(code)
    name = specs.require_text(name, "name")
    kind = specs.require_choice(kind, specs.FLOW_METER_KINDS, "kind")
    range_max = specs.require_positive(range_max_m3h, "range_max_m3h")
    accuracy = specs.require_positive(accuracy_pct, "accuracy_pct")
    if accuracy > 50.0:
        raise invalid("accuracy_pct", "must be at most 50")
    if (
        isinstance(calibration_interval_days, bool)
        or not isinstance(calibration_interval_days, int)
        or calibration_interval_days < 1
    ):
        raise invalid("calibration_interval_days", "must be a positive whole number")
    installed = specs.parse_date(installed_on, "installed_on").isoformat() if installed_on else None
    with store.transaction():
        plant = plants.get_plant(store, plant_code)
        if store.exists("flow_meters", code):
            raise duplicate("flow meter", code)
        store.execute(
            "INSERT INTO flow_meters (code, plant_code, name, kind, location,"
            " range_max_m3h, accuracy_pct, calibration_interval_days,"
            " installed_on, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_service', ?)",
            (
                code,
                plant["code"],
                name,
                kind,
                location.strip(),
                range_max,
                accuracy,
                calibration_interval_days,
                installed,
                specs.format_datetime(specs.now_utc()),
            ),
        )
        store.audit(actor, "create", "flow_meter", code, str(plant["code"]))
    return get_meter(store, code)


def _error_pct(reference: float, meter: float) -> float:
    return round(100.0 * (meter - reference) / reference, 3)


def latest_check(store: Store, meter_code: str) -> dict[str, Any] | None:
    return store.query_one(
        "SELECT * FROM flow_meter_checks WHERE meter_code = ?"
        " ORDER BY checked_on DESC, code DESC LIMIT 1",
        (meter_code,),
    )


def get_meter(store: Store, code: str) -> dict[str, Any]:
    meter = store.fetch_code("flow_meters", "flow meter", code)
    check = latest_check(store, str(meter["code"]))
    return {
        **meter,
        "latest_check_on": check["checked_on"] if check else None,
        "latest_error_pct": _error_pct(float(check["reference_m3h"]), float(check["meter_m3h"]))
        if check
        else None,
        "next_due_on": check["next_due_on"] if check else None,
    }


def list_meters(
    store: Store, plant_code: str | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    rows = store.list_plant_status(
        "flow_meters", "plant_code, code", plant_code, status, specs.FLOW_METER_STATUSES
    )
    return [get_meter(store, str(row["code"])) for row in rows]


def set_status(store: Store, actor: str | None, code: str, status: str) -> dict[str, Any]:
    actor = require_actor(actor)
    target = specs.require_choice(status, specs.FLOW_METER_STATUSES, "status")
    with store.transaction():
        meter = store.fetch_code("flow_meters", "flow meter", code)
        specs.require_transition("flow meter", TRANSITIONS, str(meter["status"]), target)
        if target == "in_service" and meter["status"] == "suspect":
            check = latest_check(store, str(meter["code"]))
            if check is None or check["result"] == "fail":
                raise conflict("a suspect meter needs a passing check before returning")
        store.execute("UPDATE flow_meters SET status = ? WHERE code = ?", (target, meter["code"]))
        store.audit(actor, "status", "flow_meter", str(meter["code"]), target)
    return get_meter(store, str(meter["code"]))
