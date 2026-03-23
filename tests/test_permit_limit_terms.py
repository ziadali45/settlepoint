"""Consent limit-term register: kinds, lifecycle and overlap rules."""

from __future__ import annotations

import pytest

from settlepoint import compliance, permit_terms
from settlepoint.errors import DomainError
from settlepoint.store import Store

ACTOR = "alice"


def _permit(store: Store) -> None:
    compliance.create_permit(
        store, ACTOR, "P1", "NORTH", "EA", "2026-01-01", "2030-12-31"
    )


def _term(store: Store, code: str = "T1", **overrides: object) -> dict[str, object]:
    kwargs: dict[str, object] = {
        "parameter": "bod5",
        "limit_value": 25.0,
        "unit": "mg/L",
        "effective_from": "2026-01-01",
    }
    kwargs.update(overrides)
    return permit_terms.create_term(store, ACTOR, code, "P1", **kwargs)  # type: ignore[arg-type]


def test_percentile_term_defaults_to_95th(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    term = _term(store)
    assert term["status"] == "draft"
    assert term["limit_kind"] == "percentile"
    assert term["percentile"] == 95.0
    assert term["window_days"] == 90
    assert term["alert_fraction"] == 0.85
    assert permit_terms.assessment_percentile(term) == 95.0


def test_absolute_and_mean_terms_carry_no_percentile(
    store: Store, plant: dict[str, object]
) -> None:
    _permit(store)
    absolute = _term(store, "TA", limit_kind="absolute", percentile=None, limit_value=50.0)
    mean = _term(store, "TM", limit_kind="mean", percentile=None, averaging="monthly")
    assert absolute["percentile"] is None
    # Absolute terms are judged at the stated p99 proxy, means at p50.
    assert permit_terms.assessment_percentile(absolute) == 99.0
    assert permit_terms.assessment_percentile(mean) == 50.0
    with pytest.raises(DomainError, match="only percentile terms"):
        _term(store, "TX", limit_kind="absolute", percentile=95.0)


def test_term_validation_rejects_bad_values(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    with pytest.raises(DomainError, match="between 50 and 100"):
        _term(store, "T1", percentile=50.0)
    with pytest.raises(DomainError, match="between 50 and 100"):
        _term(store, "T1", percentile=100.0)
    with pytest.raises(DomainError, match="alert_fraction"):
        _term(store, "T1", alert_fraction=0.4)
    with pytest.raises(DomainError, match="alert_fraction"):
        _term(store, "T1", alert_fraction=1.01)
    with pytest.raises(DomainError, match="limit_value"):
        _term(store, "T1", limit_value=0.0)
    with pytest.raises(DomainError, match="effective_to"):
        _term(store, "T1", effective_to="2025-12-31")
    with pytest.raises(DomainError, match="unit"):
        _term(store, "T1", unit="NTU")
    with pytest.raises(DomainError, match="window_days"):
        _term(store, "T1", window_days=6)


def test_duplicate_term_code_refused(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    _term(store)
    with pytest.raises(DomainError, match="already exists|duplicate"):
        _term(store)


def test_activation_overlap_guard(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    _term(store, "T1")
    _term(store, "T2", effective_from="2026-06-01", limit_value=20.0)
    permit_terms.set_term_status(store, ACTOR, "T1", "active")
    # T2 overlaps the live T1 slot (same determinand/kind/averaging).
    with pytest.raises(DomainError, match="already covers"):
        permit_terms.set_term_status(store, ACTOR, "T2", "active")
    permit_terms.set_term_status(store, ACTOR, "T1", "superseded")
    activated = permit_terms.set_term_status(store, ACTOR, "T2", "active")
    assert activated["status"] == "active"


def test_non_overlapping_terms_can_both_activate(
    store: Store, plant: dict[str, object]
) -> None:
    _permit(store)
    _term(store, "T1", effective_to="2026-12-31")
    _term(store, "T2", effective_from="2027-01-01", limit_value=20.0)
    _term(store, "T3", parameter="tss", limit_value=35.0)
    for code in ("T1", "T2", "T3"):
        assert permit_terms.set_term_status(store, ACTOR, code, "active")["status"] == "active"


def test_term_lifecycle_transitions(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    _term(store)
    with pytest.raises(DomainError, match="cannot move|transition"):
        permit_terms.set_term_status(store, ACTOR, "T1", "superseded")
    permit_terms.set_term_status(store, ACTOR, "T1", "active")
    with pytest.raises(DomainError):
        permit_terms.set_term_status(store, ACTOR, "T1", "draft")
    permit_terms.set_term_status(store, ACTOR, "T1", "retired")
    with pytest.raises(DomainError):
        permit_terms.set_term_status(store, ACTOR, "T1", "active")


def test_list_terms_filters(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    _term(store, "T1")
    _term(store, "T2", parameter="tss", limit_kind="absolute", percentile=None)
    _term(store, "T3", parameter="ammonia_n", limit_value=5.0)
    permit_terms.set_term_status(store, ACTOR, "T1", "active")
    assert [row["code"] for row in permit_terms.list_terms(store)] == ["T3", "T1", "T2"]
    assert [row["code"] for row in permit_terms.list_terms(store, status="active")] == ["T1"]
    absolute = permit_terms.list_terms(store, limit_kind="absolute")
    assert [row["code"] for row in absolute] == ["T2"]
    assert absolute[0]["plant_code"] == "NORTH"
    bod = permit_terms.list_terms(store, parameter="bod5")
    assert [row["code"] for row in bod] == ["T1"]


def test_effective_terms_respect_window(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    _term(store, "T1", effective_to="2026-12-31")
    _term(store, "T2", parameter="tss", effective_from="2027-01-01")
    _term(store, "T3", parameter="ammonia_n")
    permit_terms.set_term_status(store, ACTOR, "T1", "active")
    permit_terms.set_term_status(store, ACTOR, "T2", "active")
    # T3 stays draft: never in force.
    in_2026 = permit_terms.effective_terms(store, "2026-06-01")
    assert [row["code"] for row in in_2026] == ["T1"]
    in_2027 = permit_terms.effective_terms(store, "2027-06-01")
    assert [row["code"] for row in in_2027] == ["T2"]
    assert permit_terms.effective_terms(store, "2026-06-01", "SOUTH") == []


def test_register_summary_counts(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    _term(store, "T1")
    _term(store, "T2", parameter="tss", limit_kind="absolute", percentile=None)
    _term(store, "T3", parameter="tss", limit_kind="mean", percentile=None,
          averaging="monthly")
    permit_terms.set_term_status(store, ACTOR, "T1", "active")
    permit_terms.set_term_status(store, ACTOR, "T2", "active")
    summary = permit_terms.register_summary(store, as_of="2026-06-01")
    assert summary["terms"] == 3
    assert summary["in_force"] == 2
    assert summary["determinands"] == ["bod5", "tss"]
    assert summary["by_kind"] == {"percentile": 1, "absolute": 1, "mean": 1}
    assert summary["by_status"] == {
        "draft": 1,
        "active": 2,
        "superseded": 0,
        "retired": 0,
    }
    assert summary["partial"] is False
    empty = permit_terms.register_summary(store, "SOUTH", "2026-06-01")
    assert empty["terms"] == 0
    assert empty["partial"] is True


def test_ph_term_limit_capped(store: Store, plant: dict[str, object]) -> None:
    _permit(store)
    with pytest.raises(DomainError, match="pH"):
        _term(store, "TPH", parameter="ph", limit_value=15.0, unit="pH")
    term = _term(store, "TPH", parameter="ph", limit_value=9.0, unit="pH")
    assert term["limit_value"] == 9.0
