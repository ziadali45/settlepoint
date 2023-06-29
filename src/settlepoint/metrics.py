"""Operational metrics in Prometheus text exposition format.

The CLI is the system of record; this module projects its state into
gauges a monitoring stack can scrape and alert on: open work,
unacknowledged alarms, overdue money, stock below reorder, permits
expiring, database size and health. Values are computed from the same
tables the domain modules maintain, so a metric can never disagree
with the corresponding report. Rendering follows the Prometheus
exposition format (HELP/TYPE lines, labelled samples, escaped label
values) without taking a dependency for a text format.
"""

from __future__ import annotations

from typing import Any

from settlepoint import specs
from settlepoint.health import health_report, table_counts
from settlepoint.store import Store


def _scalar(store: Store, sql: str, params: tuple[Any, ...] = ()) -> float:
    row = store.query_one_required(sql, params)
    value = next(iter(row.values()))
    return float(value or 0)


def collect_metrics(store: Store) -> list[dict[str, Any]]:
    """Every gauge as {name, help, value, labels} dicts."""
    today = specs.now_utc().date().isoformat()
    health = health_report(store)
    metrics: list[dict[str, Any]] = []

    def add(name: str, help_text: str, value: float, labels: dict[str, str] | None = None) -> None:
        metrics.append({"name": name, "help": help_text, "value": value, "labels": labels or {}})

    add(
        "settlepoint_up",
        "1 when database health checks pass",
        1.0 if health["status"] == "ok" else 0.0,
    )
    add("settlepoint_schema_version", "Applied schema version", float(health["schema_version"]))
    add("settlepoint_database_pages", "SQLite page count", float(health["page_count"]))
    add("settlepoint_total_rows", "Rows across application tables", float(health["total_rows"]))
    for table, count in table_counts(store).items():
        add("settlepoint_table_rows", "Rows per application table", float(count), {"table": table})
    for status in specs.PLANT_STATUSES:
        add(
            "settlepoint_plants",
            "Plants by status",
            _scalar(store, "SELECT COUNT(*) FROM plants WHERE status = ?", (status,)),
            {"status": status},
        )
    add(
        "settlepoint_open_work_orders",
        "Work orders not completed or cancelled",
        _scalar(
            store,
            "SELECT COUNT(*) FROM work_orders WHERE status IN ('open', 'in_progress', 'on_hold')",
        ),
    )
    add(
        "settlepoint_overdue_work_orders",
        "Open work orders past due date",
        _scalar(
            store,
            "SELECT COUNT(*) FROM work_orders"
            " WHERE status IN ('open', 'in_progress', 'on_hold')"
            " AND due_on IS NOT NULL AND due_on < ?",
            (today,),
        ),
    )
    for severity in specs.ALARM_SEVERITIES:
        add(
            "settlepoint_active_alarms",
            "Unacknowledged alarms by severity",
            _scalar(
                store,
                "SELECT COUNT(*) FROM alarms WHERE status = 'active' AND severity = ?",
                (severity,),
            ),
            {"severity": severity},
        )
    add(
        "settlepoint_outstanding_cents",
        "Invoice balance outstanding in cents",
        _scalar(
            store,
            "SELECT COALESCE(SUM(total_cents - paid_cents), 0) FROM invoices"
            " WHERE status IN ('issued', 'part_paid')",
        ),
    )
    add(
        "settlepoint_overdue_cents",
        "Overdue invoice balance in cents",
        _scalar(
            store,
            "SELECT COALESCE(SUM(total_cents - paid_cents), 0) FROM invoices"
            " WHERE status IN ('issued', 'part_paid')"
            " AND COALESCE(due_on, period_end) < ?",
            (today,),
        ),
    )
    add(
        "settlepoint_stock_below_reorder",
        "Chemical stock lines below reorder level",
        _scalar(
            store,
            "SELECT COUNT(*) FROM chemical_stock s"
            " JOIN chemicals c ON c.code = s.chemical_code"
            " WHERE s.quantity < c.reorder_level",
        ),
    )
    add(
        "settlepoint_permits_expiring_90d",
        "Active permits expiring within 90 days",
        _scalar(
            store,
            "SELECT COUNT(*) FROM permits WHERE status = 'active'"
            " AND expires_on BETWEEN ? AND date(?, '+90 days')",
            (today, today),
        ),
    )
    add(
        "settlepoint_open_incidents",
        "Incidents not closed",
        _scalar(store, "SELECT COUNT(*) FROM incidents WHERE status != 'closed'"),
    )
    return metrics


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render_prometheus(metrics: list[dict[str, Any]]) -> str:
    """Render gauges in Prometheus text exposition format."""
    lines: list[str] = []
    seen: set[str] = set()
    for metric in metrics:
        name = str(metric["name"])
        if name not in seen:
            seen.add(name)
            lines.append(f"# HELP {name} {metric['help']}")
            lines.append(f"# TYPE {name} gauge")
        labels = metric["labels"]
        label_text = ""
        if labels:
            pairs = ",".join(
                f'{key}="{_escape_label(str(value))}"' for key, value in sorted(labels.items())
            )
            label_text = "{" + pairs + "}"
        value = float(metric["value"])
        rendered = str(int(value)) if value == int(value) else repr(value)
        lines.append(f"{name}{label_text} {rendered}")
    return "\n".join(lines) + "\n"
