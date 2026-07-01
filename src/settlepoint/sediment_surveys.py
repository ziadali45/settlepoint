"""Sediment surveys recorded inside survey campaigns.

Campaigns, accumulation rates and cleansing prioritisation live
in ``sediment_mgmt``; this module owns the per-pipe survey rows
themselves. A survey is only valid inside its campaign window,
in the campaign catchment, and at most once per pipe per
campaign, so repeat campaigns measure change rather than
duplicating a single depth.
"""

from __future__ import annotations

from typing import Any

from settlepoint import flushing, network_assets, queries, specs
from settlepoint.errors import conflict, duplicate, invalid
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
_SURVEY_SELECT = (
    "SELECT s.*, s.depth_mm AS sediment_depth_mm, s.grade AS sediment_grade,"
    " p.diameter_mm, p.length_m, p.catchment_code, c.method AS campaign_method"
    " FROM sediment_surveys s JOIN pipe_segments p ON p.code = s.pipe_code"
    " JOIN sediment_campaigns c ON c.code = s.campaign_code"
)


def _dress_survey(row: Row) -> Row:
    return flushing.sediment_verdict(row)


def list_surveys(
    store: Store,
    campaign_code: str | None = None,
    catchment_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    campaign = specs.optional_code(campaign_code, "campaign")
    catchment = specs.optional_code(catchment_code, "catchment")
    return queries.dated_rows(
        store,
        _SURVEY_SELECT + " WHERE (? IS NULL OR s.campaign_code = ?)"
        " AND (? IS NULL OR p.catchment_code = ?)"
        " AND (? IS NULL OR s.surveyed_on >= ?) AND (? IS NULL OR s.surveyed_on <= ?)"
        " ORDER BY s.surveyed_on, s.pipe_code, s.code",
        [campaign, catchment],
        since,
        until,
        _dress_survey,
    )


def record_survey(
    store: Store,
    actor: str | None,
    code: str,
    campaign_code: str,
    pipe_code: str,
    surveyed_on: str,
    survey_depth_mm: float,
    survey_grade: int,
    survey_length_m: float,
    *,
    survey_note: str = "",
) -> Row:
    """Record one pipe's sediment depth inside a campaign window."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(surveyed_on, "surveyed_on")
    depth = specs.require_non_negative(survey_depth_mm, "depth_mm")
    grade = specs.require_condition_grade(survey_grade, "grade")
    length = specs.require_positive(survey_length_m, "surveyed_length_m")
    with store.transaction():
        campaign = queries.code_row(
            store,
            "SELECT * FROM sediment_campaigns WHERE code = ?",
            "sediment campaign",
            campaign_code,
        )
        if campaign["status"] in ("complete", "cancelled"):
            raise conflict(f"campaign {campaign['code']} is {campaign['status']}")
        if not str(campaign["starts_on"]) <= day.isoformat() <= str(campaign["ends_on"]):
            raise invalid("surveyed_on", "outside the campaign window")
        pipe = network_assets.get_pipe(store, pipe_code)
        if pipe["catchment_code"] != campaign["catchment_code"]:
            raise conflict("pipe belongs to a different catchment than the campaign")
        if depth > float(pipe["diameter_mm"]):
            raise invalid("depth_mm", "cannot exceed the pipe diameter")
        if length > float(pipe["length_m"]):
            raise invalid("surveyed_length_m", "cannot exceed the pipe length")
        if store.exists("sediment_surveys", code):
            raise duplicate("sediment survey", code)
        clash = store.query_one(
            "SELECT code FROM sediment_surveys WHERE campaign_code = ? AND pipe_code = ?",
            (campaign["code"], pipe["code"]),
        )
        if clash is not None:
            raise conflict(f"pipe already surveyed in this campaign as {clash['code']}")
        store.insert_row(
            "sediment_surveys",
            {
                "code": code,
                "campaign_code": campaign["code"],
                "pipe_code": pipe["code"],
                "surveyed_on": day.isoformat(),
                "depth_mm": depth,
                "grade": grade,
                "surveyed_length_m": length,
                "note": specs.optional_text(survey_note, "note"),
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "survey", "sediment_campaign", str(campaign["code"]), str(pipe["code"]))
    return next(s for s in list_surveys(store, str(campaign["code"])) if s["code"] == code)


def surveys_by_pipe(store: Store, catchment_code: str, as_of: str) -> dict[str, list[Row]]:
    """Surveys of a catchment up to ``as_of``, grouped by pipe."""
    by_pipe: dict[str, list[Row]] = {}
    for survey in list_surveys(store, None, catchment_code):
        if str(survey["surveyed_on"]) <= as_of:
            by_pipe.setdefault(str(survey["pipe_code"]), []).append(survey)
    return by_pipe
