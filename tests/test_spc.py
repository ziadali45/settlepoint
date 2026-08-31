"""SPC: statistics helpers, Shewhart rules, baselines, capability."""

from __future__ import annotations

import math

import pytest

from settlepoint import compliance_samples, spc, spc_stats
from settlepoint.errors import DomainError
from settlepoint.store import Store
from tests.conftest import ACTOR


def _seed(store: Store, values: list[float], start_day: int = 1) -> None:
    for offset, value in enumerate(values):
        code = f"S{start_day + offset:03d}"
        compliance_samples.create_sample(
            store,
            ACTOR,
            code,
            "NORTH",
            "effluent",
            f"2026-03-{start_day + offset:02d}T08:00:00Z",
            "sam",
        )
        compliance_samples.add_result(store, ACTOR, code, "bod5", value, "mg/L")


def test_statistics_helpers_exact_values() -> None:
    assert spc_stats.mean([2.0, 4.0, 9.0]) == 5.0
    assert spc_stats.sample_stddev([5.0]) == 0.0
    assert spc_stats.sample_stddev([2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0]) == pytest.approx(
        math.sqrt(32.0 / 7.0)
    )
    assert spc_stats.percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    assert spc_stats.percentile([1.0, 2.0, 3.0, 4.0], 95) == pytest.approx(3.85)
    assert spc_stats.percentile([7.0], 95) == 7.0
    assert spc_stats.normal_cdf(0.0) == 0.5
    assert spc_stats.normal_cdf(1.96) == pytest.approx(0.975, abs=0.001)
    with pytest.raises(DomainError):
        spc_stats.mean([])
    with pytest.raises(DomainError):
        spc_stats.percentile([1.0], 101)


def test_control_chart_flags_outlier_and_run(store: Store, plant: dict[str, object]) -> None:
    _seed(store, [10.0, 11.0, 9.0, 10.0, 11.0, 9.0, 10.0, 11.0, 40.0])
    chart = spc.control_chart(store, "NORTH", "effluent", "bod5", centre=10.0, spread=1.0)
    assert chart["samples"] == 9
    assert chart["max"] == 40.0
    assert chart["upper_control_limit"] == 13.0
    assert chart["lower_warning_limit"] == 8.0
    rules = {(hit["index"], hit["rule"]) for hit in chart["violations"]}
    assert (8, "beyond_3sigma") in rules
    assert chart["points"][8]["z"] == 30.0
    assert chart["in_control"] is False
    assert chart["partial"] is False
    assert chart["upper_control_limit"] > chart["centre_line"]


def test_control_chart_empty_series_is_partial(store: Store, plant: dict[str, object]) -> None:
    chart = spc.control_chart(store, "NORTH", "effluent", "cod")
    assert chart["samples"] == 0
    assert chart["in_control"] is False
    assert chart["partial"] is True
    with pytest.raises(DomainError):
        spc.control_chart(store, "NORTH", "effluent", "not_a_parameter")


def test_baseline_requires_enough_samples(store: Store, plant: dict[str, object]) -> None:
    _seed(store, [10.0, 11.0, 9.0])
    with pytest.raises(DomainError) as excinfo:
        spc.set_baseline(store, ACTOR, "NORTH", "effluent", "bod5", "2026-03-01", "2026-03-31")
    assert excinfo.value.code == "invalid_input"
    with pytest.raises(DomainError) as missing:
        spc.get_baseline(store, "NORTH", "effluent", "bod5")
    assert missing.value.code == "not_found"


def test_baseline_freezes_reference_and_detects_shift(
    store: Store, plant: dict[str, object]
) -> None:
    _seed(store, [10.0, 11.0, 9.0, 10.0, 11.0, 9.0, 10.0, 11.0, 9.0, 10.0])
    baseline = spc.set_baseline(
        store, ACTOR, "NORTH", "effluent", "bod5", "2026-03-01", "2026-03-10"
    )
    assert baseline["sample_count"] == 10
    assert baseline["mean_value"] == pytest.approx(10.0)
    assert baseline["upper_control_limit"] > baseline["mean_value"]
    assert [row["parameter"] for row in spc.list_baselines(store, "NORTH")] == ["bod5"]
    _seed(store, [16.0, 17.0, 16.0], start_day=20)
    chart = spc.chart_against_baseline(
        store, "NORTH", "effluent", "bod5", "2026-03-20", "2026-03-31"
    )
    assert chart["samples"] == 3
    assert chart["mean_shift"] == pytest.approx(6.333333, abs=0.001)
    assert chart["mean_shift_sigma"] > 3.0
    assert chart["in_control"] is False


def test_capability_against_permit_limit(store: Store, plant: dict[str, object]) -> None:
    _seed(store, [10.0, 11.0, 9.0, 10.0, 11.0, 9.0, 10.0, 11.0, 9.0, 10.0])
    result = spc.capability(store, "NORTH", "effluent", "bod5", 25.0)
    assert result["samples"] == 10
    assert result["mean"] == pytest.approx(10.0)
    assert result["observed_above_limit"] == 0
    assert result["cpu"] > 1.33
    assert result["capable"] is True
    assert result["expected_breach_ppm_normal"] < 1.0
    tight = spc.capability(store, "NORTH", "effluent", "bod5", 10.5)
    assert tight["capable"] is False
    assert tight["observed_above_pct"] == 30.0
    with pytest.raises(DomainError):
        spc.capability(store, "NORTH", "effluent", "cod", 25.0)
