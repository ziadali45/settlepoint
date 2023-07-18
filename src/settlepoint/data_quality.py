"""Data-quality audit: records that undermine every other report.

Analytics are only as good as the records beneath them. This audit
looks for the gaps that silently distort operations reporting:
plants with no recent flow readings, samples never resulted, assets
never condition-graded, stale draft invoices, catchments with no
population equivalent, chemicals with no stock line, and permits
expiring without a renewal in flight. Each check returns the
offending codes so fixing the data is a worklist, and the summary
score is the share of checks passing clean.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.errors import invalid
from settlepoint.store import Store


def _definitions(day: str, stale_days: int) -> list[tuple[str, str, str, tuple[Any, ...]]]:
    """(name, description, SQL returning codes, params) per check."""
    stale = f"-{stale_days} days"
    return [
        (
            "plants_without_recent_flow",
            f"active plants with no flow reading in {stale_days} days",
            "SELECT p.code FROM plants p WHERE p.status = 'active' AND NOT EXISTS"
            " (SELECT 1 FROM flow_readings f WHERE f.plant_code = p.code"
            "  AND f.reading_date >= date(?, ?)) ORDER BY p.code",
            (day, stale),
        ),
        (
            "samples_without_results",
            "samples with no laboratory result",
            "SELECT s.code FROM samples s WHERE NOT EXISTS"
            " (SELECT 1 FROM lab_results r WHERE r.sample_code = s.code)"
            " ORDER BY s.code",
            (),
        ),
        (
            "assets_without_condition_grade",
            "assets never condition-graded",
            "SELECT a.code FROM assets a WHERE a.status != 'retired'"
            " AND NOT EXISTS (SELECT 1 FROM condition_assessments c"
            "  WHERE c.asset_code = a.code) ORDER BY a.code",
            (),
        ),
        (
            "stale_draft_invoices",
            f"draft invoices older than {stale_days} days",
            "SELECT code FROM invoices WHERE status = 'draft'"
            " AND date(created_at) < date(?, ?) ORDER BY code",
            (day, stale),
        ),
        (
            "catchments_without_population",
            "active catchments with zero population equivalent",
            "SELECT code FROM catchments WHERE status = 'active'"
            " AND population_equivalent = 0 ORDER BY code",
            (),
        ),
        (
            "chemicals_without_stock",
            "catalogue chemicals with no stock line anywhere",
            "SELECT c.code FROM chemicals c WHERE NOT EXISTS"
            " (SELECT 1 FROM chemical_stock s WHERE s.chemical_code = c.code)"
            " ORDER BY c.code",
            (),
        ),
        (
            "permits_expiring_without_renewal",
            "active permits expiring within 90 days with no open renewal",
            "SELECT p.code FROM permits p WHERE p.status = 'active'"
            " AND p.expires_on BETWEEN ? AND date(?, '+90 days')"
            " AND NOT EXISTS (SELECT 1 FROM permit_renewals r"
            "  WHERE r.permit_code = p.code"
            "  AND r.status IN ('draft', 'submitted')) ORDER BY p.code",
            (day, day),
        ),
        (
            "overdue_work_orders",
            "open work orders past due date",
            "SELECT code FROM work_orders"
            " WHERE status IN ('open', 'in_progress', 'on_hold')"
            " AND due_on IS NOT NULL AND due_on < ? ORDER BY code",
            (day,),
        ),
    ]


def data_quality_report(
    store: Store, as_of: str | None = None, stale_days: int = 30
) -> dict[str, Any]:
    day = specs.as_of_day(as_of)
    if stale_days < 1:
        raise invalid("stale_days", "must be positive")
    checks: list[dict[str, Any]] = []
    for name, description, sql, params in _definitions(day.isoformat(), stale_days):
        codes = [str(row["code"]) for row in store.query_all(sql, params)]
        checks.append(
            {
                "check": name,
                "description": description,
                "issues": len(codes),
                "codes": codes,
                "passing": not codes,
            }
        )
    passing = sum(1 for check in checks if check["passing"])
    return {
        "as_of": day.isoformat(),
        "stale_days": stale_days,
        "checks": checks,
        "checks_passing": passing,
        "checks_total": len(checks),
        "score_pct": round(100.0 * passing / len(checks), 2) if checks else 100.0,
        "total_issues": sum(int(check["issues"]) for check in checks),
    }
