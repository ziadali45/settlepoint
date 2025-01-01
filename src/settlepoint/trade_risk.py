"""Trade-effluent discharger risk scoring.

Consents, discharges and sampled results stay in ``trade`` (and
charging in ``charging``, grease traps in ``fog``); this module
scores how much attention one consent deserves. Each assessment
looks back 365 days from its date and combines four weighted
components into a 0-100 score:

- load variability (25): ``25 * min(cv, 1)`` where ``cv`` is the
  coefficient of variation (population stdev / mean) of daily
  discharge flow in the window; fewer than two discharge days
  gives cv 0 and the assessment is flagged partial.
- toxic/inhibitory substances (25): ``min(25, 5 * toxic +
  10 * inhibitory)`` substance counts declared by the assessor,
  inhibitory substances weighing double because they can upset
  the biology, not just pass through.
- compliance history (30): ``min(30, 6 * breaches)`` where a
  breach is a flow day over the consent maximum or a sampled
  result over its consent limit, both counted from ``trade``
  records in the window.
- spill history (20): ``min(20, 5 * spills + min(10, volume))``
  for spills in the last 12 months, volume in cubic metres.

Bands set the inspection interval: low (<25) yearly, moderate
(<50) half-yearly, high (<75) quarterly, critical (>=75)
monthly. Component scores are stored with the assessment so a
score can always be explained after the underlying records age.
"""

from __future__ import annotations

import math
from datetime import timedelta
from typing import Any

from settlepoint import entities, specs, trade
from settlepoint.errors import duplicate, invalid, not_found
from settlepoint.store import Store, require_actor

Row = dict[str, Any]
BANDS = ("low", "moderate", "high", "critical")
INSPECTION_OUTCOMES = ("satisfactory", "advisory", "enforcement")
WEIGHTS = {"variability": 25.0, "substances": 25.0, "compliance": 30.0, "spills": 20.0}
ASSESSMENT_REGISTRY = entities.Registry(
    "trade_risk_assessments", "trade risk assessment", "trade_risk_assessment"
)
INSPECTION_REGISTRY = entities.Registry(
    "trade_risk_inspections", "trade risk inspection", "trade_risk_inspection"
)


def band_for(score: float) -> tuple[str, int]:
    """Risk band and inspection interval in days for a total score."""
    if score < 25.0:
        return "low", 365
    if score < 50.0:
        return "moderate", 180
    if score < 75.0:
        return "high", 90
    return "critical", 30


def component_scores(
    cv: float, toxic: int, inhibitory: int, breaches: int, spills: int, spill_volume_m3: float
) -> dict[str, float]:
    """The four weighted components; see the module docstring."""
    return {
        "variability_score": round(WEIGHTS["variability"] * min(cv, 1.0), 2),
        "substance_score": round(min(25.0, 5.0 * toxic + 10.0 * inhibitory), 2),
        "compliance_score": round(min(30.0, 6.0 * breaches), 2),
        "spill_score": round(min(20.0, 5.0 * spills + min(10.0, spill_volume_m3)), 2),
    }


def _window_stats(store: Store, consent: Row, assessed_on: str) -> Row:
    """Discharge variability and breach counts for the lookback."""
    start = (specs.parse_date(assessed_on, "assessed_on") - timedelta(days=364)).isoformat()
    flows = store.query_all(
        "SELECT flow_m3 FROM consent_discharges WHERE consent_code = ?"
        " AND discharge_date BETWEEN ? AND ? ORDER BY discharge_date",
        (consent["code"], start, assessed_on),
    )
    values = [float(row["flow_m3"]) for row in flows]
    mean = sum(values) / len(values) if values else 0.0
    if len(values) >= 2 and mean > 0:
        variance = sum((value - mean) ** 2 for value in values) / len(values)
        cv = math.sqrt(variance) / mean
    else:
        cv = 0.0
    window = (consent["code"], start, assessed_on)
    breaches = store.query_one_required(
        "SELECT"
        " (SELECT COUNT(*) FROM consent_discharges d WHERE d.consent_code = ?"
        "  AND d.discharge_date BETWEEN ? AND ? AND d.flow_m3 > ?) AS flow_breaches,"
        " (SELECT COUNT(*) FROM consent_results r"
        "  JOIN consent_limits l ON l.consent_code = r.consent_code"
        "  AND l.parameter = r.parameter AND l.unit = r.unit"
        "  WHERE r.consent_code = ? AND r.discharge_date BETWEEN ? AND ?"
        "  AND r.value > l.limit_value) AS result_breaches,"
        " (SELECT COUNT(*) FROM consent_results r"
        "  JOIN consent_limits l ON l.consent_code = r.consent_code"
        "  AND l.parameter = r.parameter AND l.unit = r.unit"
        "  WHERE r.consent_code = ? AND r.discharge_date BETWEEN ? AND ?)"
        "  AS assessed_results",
        (*window, float(consent["max_daily_flow_m3"]), *window, *window),
    )
    return {
        "window_start": start,
        "discharge_days": len(values),
        "load_variability_cv": round(cv, 4),
        "mean_utilisation_pct": (
            round(100.0 * mean / float(consent["max_daily_flow_m3"]), 2) if values else 0.0
        ),
        "flow_breaches": int(breaches["flow_breaches"]),
        "result_breaches": int(breaches["result_breaches"]),
        "assessed_results": int(breaches["assessed_results"]),
    }


_ASSESSMENT_SELECT = (
    "SELECT a.*, c.customer_code, c.plant_code, c.status AS consent_status,"
    " c.max_daily_flow_m3 FROM trade_risk_assessments a"
    " JOIN trade_consents c ON c.code = a.consent_code"
)


def _assessment_payload(row: Row) -> Row:
    return {**row, "partial": int(row["discharge_days"]) < 2}


def assess(
    store: Store,
    actor: str | None,
    code: str,
    consent_code: str,
    assessed_on: str,
    *,
    toxic_substance_count: int = 0,
    inhibitory_substance_count: int = 0,
    spill_count_12m: int = 0,
    spill_volume_m3: float = 0.0,
    notes: str = "",
) -> Row:
    """Score one consent; variability and breaches are derived."""
    actor = require_actor(actor)
    code = specs.require_code(code)
    day = specs.parse_date(assessed_on, "assessed_on")
    toxic = specs.require_non_negative_int(toxic_substance_count, "toxic_substance_count")
    inhibitory = specs.require_non_negative_int(
        inhibitory_substance_count, "inhibitory_substance_count"
    )
    spills = specs.require_non_negative_int(spill_count_12m, "spill_count_12m")
    volume = specs.require_non_negative(spill_volume_m3, "spill_volume_m3")
    if spills == 0 and volume > 0:
        raise invalid("spill_volume_m3", "spill volume without a spill count")
    with store.transaction():
        consent = trade.get_consent(store, consent_code)
        if store.exists("trade_risk_assessments", code):
            raise duplicate("trade risk assessment", code)
        stats = _window_stats(store, consent, day.isoformat())
        breaches = int(stats["flow_breaches"]) + int(stats["result_breaches"])
        scores = component_scores(
            float(stats["load_variability_cv"]), toxic, inhibitory, breaches, spills, volume
        )
        total = round(sum(scores.values()), 2)
        band, interval = band_for(total)
        store.insert_row(
            "trade_risk_assessments",
            {
                "code": code,
                "consent_code": consent["code"],
                "assessed_on": day.isoformat(),
                "discharge_days": stats["discharge_days"],
                "load_variability_cv": stats["load_variability_cv"],
                "mean_utilisation_pct": stats["mean_utilisation_pct"],
                "toxic_substance_count": toxic,
                "inhibitory_substance_count": inhibitory,
                "compliance_breaches": breaches,
                "assessed_results": stats["assessed_results"],
                "spill_count_12m": spills,
                "spill_volume_m3": volume,
                **scores,
                "total_score": total,
                "band": band,
                "inspection_interval_days": interval,
                "next_inspection_on": (day + timedelta(days=interval)).isoformat(),
                "notes": specs.optional_text(notes, "notes"),
                "created_at": specs.format_datetime(specs.now_utc()),
            },
        )
        store.audit(actor, "assess", "trade_risk_assessment", code, f"{consent['code']} {band}")
    return get_assessment(store, code)


def get_assessment(store: Store, code: str) -> Row:
    row = store.query_one(_ASSESSMENT_SELECT + " WHERE a.code = ?", (specs.require_code(code),))
    if row is None:
        raise not_found("trade risk assessment", specs.require_code(code))
    inspections = store.query_all(
        "SELECT * FROM trade_risk_inspections WHERE assessment_code = ?"
        " ORDER BY inspected_on, code",
        (row["code"],),
    )
    return {**_assessment_payload(row), "inspections": inspections, "weights": dict(WEIGHTS)}


def list_assessments(
    store: Store,
    consent_code: str | None = None,
    plant_code: str | None = None,
    band: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> list[Row]:
    consent = specs.optional_code(consent_code, "consent")
    plant = specs.optional_code(plant_code, "plant")
    checked_band = specs.optional_choice(band, BANDS, "band")
    window = specs.optional_date_range(since, until)
    rows = store.query_all(
        _ASSESSMENT_SELECT + " WHERE (? IS NULL OR a.consent_code = ?)"
        " AND (? IS NULL OR c.plant_code = ?) AND (? IS NULL OR a.band = ?)"
        " AND (? IS NULL OR a.assessed_on >= ?) AND (? IS NULL OR a.assessed_on <= ?)"
        " ORDER BY a.assessed_on DESC, a.total_score DESC, a.code",
        (consent, consent, plant, plant, checked_band, checked_band, *window),
    )
    return [_assessment_payload(row) for row in rows]


def consent_history(store: Store, consent_code: str) -> Row:
    """Score history for one consent with movement since the last."""
    consent = trade.get_consent(store, consent_code)
    rows = store.query_all(
        _ASSESSMENT_SELECT + " WHERE a.consent_code = ? ORDER BY a.assessed_on, a.code",
        (consent["code"],),
    )
    history = [_assessment_payload(row) for row in rows]
    latest = history[-1] if history else None
    previous = history[-2] if len(history) >= 2 else None
    return {
        "consent_code": consent["code"],
        "customer_code": consent["customer_code"],
        "plant_code": consent["plant_code"],
        "assessments": history,
        "latest_band": latest["band"] if latest else None,
        "latest_score": latest["total_score"] if latest else None,
        "score_change": (
            round(float(latest["total_score"]) - float(previous["total_score"]), 2)
            if latest and previous
            else None
        ),
        "partial": latest is None,
    }


_LATEST = (
    "SELECT a.*, c.customer_code, c.plant_code, c.status AS consent_status"
    " FROM trade_risk_assessments a JOIN trade_consents c ON c.code = a.consent_code"
    " WHERE a.code = (SELECT a2.code FROM trade_risk_assessments a2"
    "  WHERE a2.consent_code = a.consent_code"
    "  ORDER BY a2.assessed_on DESC, a2.code DESC LIMIT 1)"
)


def watchlist(store: Store, plant_code: str | None = None, min_score: float = 50.0) -> Row:
    """Latest assessment per consent at or above a score, worst first."""
    plant = specs.optional_code(plant_code, "plant")
    floor = specs.require_non_negative(min_score, "min_score")
    if floor > 100.0:
        raise invalid("min_score", "must be at most 100")
    rows = store.query_all(
        _LATEST + " AND (? IS NULL OR c.plant_code = ?) AND a.total_score >= ?"
        " ORDER BY a.total_score DESC, a.consent_code",
        (plant, plant, floor),
    )
    entries = [_assessment_payload(row) for row in rows]
    return {
        "plant_code": plant,
        "min_score": floor,
        "entries": entries,
        "critical": sum(1 for row in entries if row["band"] == "critical"),
        "high": sum(1 for row in entries if row["band"] == "high"),
        "partial": not entries,
    }


def due_inspections(store: Store, as_of: str | None = None, plant_code: str | None = None) -> Row:
    """Latest assessments whose inspection date has arrived.

    An assessment stops being due once an inspection is recorded
    against it on or after its assessment date.
    """
    day = specs.as_of_day(as_of)
    plant = specs.optional_code(plant_code, "plant")
    rows = store.query_all(
        _LATEST + " AND (? IS NULL OR c.plant_code = ?) AND a.next_inspection_on <= ?"
        " AND NOT EXISTS (SELECT 1 FROM trade_risk_inspections i"
        "  WHERE i.assessment_code = a.code AND i.inspected_on >= a.assessed_on)"
        " ORDER BY a.next_inspection_on, a.total_score DESC",
        (plant, plant, day.isoformat()),
    )
    entries = [
        {
            **_assessment_payload(row),
            "days_overdue": (day - specs.parse_date(str(row["next_inspection_on"]), "due")).days,
        }
        for row in rows
    ]
    return {"as_of": day.isoformat(), "plant_code": plant, "due": entries, "partial": not entries}


def record_inspection(
    store: Store,
    actor: str | None,
    code: str,
    assessment_code: str,
    inspected_on: str,
    outcome: str,
    *,
    findings: str = "",
) -> Row:
    """Record an inspection against one risk assessment."""
    day = specs.parse_date(inspected_on, "inspected_on")
    checked_outcome = specs.require_choice(outcome, INSPECTION_OUTCOMES, "outcome")
    if checked_outcome == "enforcement" and not findings.strip():
        raise invalid("findings", "an enforcement inspection states its findings")

    def not_before_assessment(assessment: Row) -> None:
        if day.isoformat() < str(assessment["assessed_on"]):
            raise invalid("inspected_on", "must not precede the assessment")

    return entities.create_child_entity(
        store,
        require_actor(actor),
        INSPECTION_REGISTRY,
        specs.require_code(code),
        get_assessment,
        assessment_code,
        "assessment_code",
        {
            "inspected_on": day.isoformat(),
            "outcome": checked_outcome,
            "findings": specs.optional_text(findings, "findings"),
        },
        get_inspection,
        audit_prefix="assessment",
        check=not_before_assessment,
    )


def get_inspection(store: Store, code: str) -> Row:
    row = store.query_one(
        "SELECT i.*, a.consent_code, a.band, a.total_score FROM trade_risk_inspections i"
        " JOIN trade_risk_assessments a ON a.code = i.assessment_code WHERE i.code = ?",
        (specs.require_code(code),),
    )
    if row is None:
        raise not_found("trade risk inspection", specs.require_code(code))
    return row


def list_inspections(
    store: Store, consent_code: str | None = None, outcome: str | None = None
) -> list[Row]:
    consent = specs.optional_code(consent_code, "consent")
    checked = specs.optional_choice(outcome, INSPECTION_OUTCOMES, "outcome")
    return store.query_all(
        "SELECT i.*, a.consent_code, a.band, a.total_score FROM trade_risk_inspections i"
        " JOIN trade_risk_assessments a ON a.code = i.assessment_code"
        " WHERE (? IS NULL OR a.consent_code = ?) AND (? IS NULL OR i.outcome = ?)"
        " ORDER BY i.inspected_on DESC, i.code",
        (consent, consent, checked, checked),
    )
