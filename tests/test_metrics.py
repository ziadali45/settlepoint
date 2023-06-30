"""Metrics: gauges reflect domain state; exposition format is valid."""

from __future__ import annotations

from settlepoint import alarms, billing, maintenance, metrics
from settlepoint.store import Store
from tests.conftest import ACTOR


def _by_name(store: Store) -> dict[str, float]:
    return {
        str(metric["name"]): float(metric["value"])
        for metric in metrics.collect_metrics(store)
        if not metric["labels"]
    }


def test_metrics_reflect_state(store: Store, plant: dict[str, object]) -> None:
    alarms.raise_alarm(store, ACTOR, "AL1", "NORTH", "blower trip", severity="critical")
    maintenance.create_work_order(
        store, ACTOR, "WO1", "NORTH", "Inspect blower", due_on="2020-01-01"
    )
    billing.create_customer(store, ACTOR, "ACME", "Acme Foods")
    billing.create_invoice(
        store, ACTOR, "INV1", "ACME", "2020-01-01", "2020-01-31", [("Usage", 1.0, 5000)]
    )
    billing.transition_invoice(store, ACTOR, "INV1", "issued")
    values = _by_name(store)
    assert values["settlepoint_up"] == 1.0
    assert values["settlepoint_open_work_orders"] == 1.0
    assert values["settlepoint_overdue_work_orders"] == 1.0
    assert values["settlepoint_outstanding_cents"] == 5000.0
    assert values["settlepoint_overdue_cents"] == 5000.0
    labelled = {
        (str(m["name"]), str(m["labels"].get("severity"))): float(m["value"])
        for m in metrics.collect_metrics(store)
        if "severity" in m["labels"]
    }
    assert labelled[("settlepoint_active_alarms", "critical")] == 1.0
    assert labelled[("settlepoint_active_alarms", "low")] == 0.0


def test_prometheus_rendering(store: Store, plant: dict[str, object]) -> None:
    text = metrics.render_prometheus(metrics.collect_metrics(store))
    assert "# HELP settlepoint_up" in text
    assert "# TYPE settlepoint_up gauge" in text
    assert "settlepoint_up 1" in text
    assert 'settlepoint_table_rows{table="plants"} 1' in text
    assert 'settlepoint_plants{status="active"} 1' in text
    assert text.endswith("\n")
    # HELP/TYPE appear once per metric name even with many samples.
    assert text.count("# TYPE settlepoint_table_rows") == 1


def test_label_escaping() -> None:
    rendered = metrics.render_prometheus(
        [{"name": "x", "help": "h", "value": 1.5, "labels": {"a": 'b"c\\d'}}]
    )
    assert 'x{a="b\\"c\\\\d"} 1.5' in rendered
