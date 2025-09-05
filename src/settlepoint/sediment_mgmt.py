"""Sewer sediment management: survey campaigns and cleansing work.

Flushing routes and one-off sediment observations live in
``flushing``; this module owns the programme around them. A
campaign surveys pipes in one catchment over a stated window, so
repeat campaigns give an accumulation rate per pipe rather than a
single depth. Cleansing priority is a stated weighted score --
bore loss 45, gradient 20, small diameter 15, blockage history
20 -- and a cleansing package snapshots the latest surveyed
depth per pipe so before/after verification is measured against
evidence, not memory.
"""

from __future__ import annotations

from typing import Any

from settlepoint import entities, network, ranking, specs
from settlepoint.errors import conflict, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
CAMPAIGN_METHODS = ("sonar", "cctv", "manual", "profiling")
CAMPAIGN_STATUSES = ("planned", "active", "complete", "cancelled")
CAMPAIGN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "cancelled"),
    "active": ("complete", "cancelled"),
    "complete": (),
    "cancelled": (),
}
CAMPAIGN_REGISTRY = entities.Registry(
    "sediment_campaigns", "sediment campaign", "sediment_campaign"
)
_CAMPAIGN_SELECT = (
    "SELECT c.*, COUNT(s.code) AS surveyed_pipes,"
    " COALESCE(SUM(s.surveyed_length_m), 0) AS surveyed_length_m,"
    " AVG(100.0 * s.depth_mm / p.diameter_mm) AS mean_depth_pct"
    " FROM sediment_campaigns c"
    " LEFT JOIN sediment_surveys s ON s.campaign_code = c.code"
    " LEFT JOIN pipe_segments p ON p.code = s.pipe_code"
)


def _dress_campaign(row: Row) -> Row:
    row["surveyed_length_m"] = round(float(row["surveyed_length_m"]), 2)
    row["mean_depth_pct"] = (
        round(float(row["mean_depth_pct"]), 2) if row["mean_depth_pct"] is not None else None
    )
    row["coverage_pct"] = ranking.pct(int(row["surveyed_pipes"]), int(row["target_pipes"]))
    return row


def create_campaign(
    store: Store,
    actor: str | None,
    code: str,
    catchment_code: str,
    campaign_name: str,
    campaign_starts_on: str,
    campaign_ends_on: str,
    campaign_method: str,
    campaign_target_pipes: int,
) -> Row:
    """Open a planned survey campaign over one catchment window."""
    starts = specs.parse_date(campaign_starts_on, "starts_on")
    ends = specs.parse_date(campaign_ends_on, "ends_on")
    if ends < starts:
        raise invalid("ends_on", "must not precede starts_on")
    values = {
        "name": specs.require_text(campaign_name, "name"),
        "starts_on": starts.isoformat(),
        "ends_on": ends.isoformat(),
        "method": specs.require_choice(campaign_method, CAMPAIGN_METHODS, "method"),
        "target_pipes": specs.require_whole(campaign_target_pipes, "target_pipes", 1, 100000),
        "status": "planned",
    }

    def check(catchment: Row) -> None:
        if catchment["status"] == "decommissioned":
            raise conflict(f"catchment {catchment['code']} is decommissioned")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        CAMPAIGN_REGISTRY,
        specs.require_code(code),
        network.get_catchment,
        catchment_code,
        "catchment_code",
        values,
        get_campaign,
        audit_prefix="catchment",
        check=check,
    )


def get_campaign(store: Store, code: str) -> Row:
    row = store.query_one(
        _CAMPAIGN_SELECT + " WHERE c.code = ? GROUP BY c.code", (specs.require_code(code),)
    )
    if row is None:
        raise not_found("sediment campaign", specs.require_code(code))
    return _dress_campaign(row)


def list_campaigns(
    store: Store, catchment_code: str | None = None, status: str | None = None
) -> list[Row]:
    catchment = specs.optional_code(catchment_code, "catchment")
    wanted = specs.optional_choice(status, CAMPAIGN_STATUSES, "status")
    rows = store.query_all(
        _CAMPAIGN_SELECT
        + " WHERE (? IS NULL OR c.catchment_code = ?) AND (? IS NULL OR c.status = ?)"
        " GROUP BY c.code ORDER BY c.catchment_code, c.starts_on, c.code",
        (catchment, catchment, wanted, wanted),
    )
    return [_dress_campaign(row) for row in rows]


def set_campaign_status(store: Store, actor: str | None, code: str, status: str) -> Row:
    actor = require_actor(actor)
    target = specs.require_choice(status, CAMPAIGN_STATUSES, "status")
    with store.transaction():
        campaign = get_campaign(store, code)
        if target == "complete" and int(campaign["surveyed_pipes"]) == 0:
            raise conflict("a campaign with no surveys cannot be completed")
        return entities.set_status(
            store,
            actor,
            CAMPAIGN_REGISTRY,
            CAMPAIGN_TRANSITIONS,
            CAMPAIGN_STATUSES,
            get_campaign,
            code,
            target,
        )
