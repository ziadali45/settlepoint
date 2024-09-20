"""Validation rules: codes, money, dates, parameter units."""

from __future__ import annotations

import pytest

from settlepoint import specs
from settlepoint.errors import DomainError


def test_code_normalised_to_upper() -> None:
    assert specs.require_code(" north-1 ") == "NORTH-1"


@pytest.mark.parametrize("bad", ["", "has space", "dot.name", "-LEAD", "x" * 65])
def test_code_rejects_bad_shapes(bad: str) -> None:
    with pytest.raises(DomainError) as exc:
        specs.require_code(bad)
    assert exc.value.code == "invalid_input"


def test_money_parsed_to_exact_cents() -> None:
    assert specs.parse_money_cents("12.34", "price") == 1234
    assert specs.parse_money_cents("0", "price") == 0
    assert specs.parse_money_cents("7.5", "price") == 750


@pytest.mark.parametrize("bad", ["1.234", "-1", "abc", ""])
def test_money_rejects_fractional_cents_and_negatives(bad: str) -> None:
    with pytest.raises(DomainError):
        specs.parse_money_cents(bad, "price")


def test_tariff_parsed_to_exact_millicents() -> None:
    assert specs.parse_tariff_millicents("0.125", "tariff") == 12500
    assert specs.parse_tariff_millicents("0", "tariff") == 0
    assert specs.parse_tariff_millicents("1.5", "tariff") == 150000
    with pytest.raises(DomainError):
        specs.parse_tariff_millicents("0.000001", "tariff")
    with pytest.raises(DomainError):
        specs.parse_tariff_millicents("-0.1", "tariff")


def test_format_money() -> None:
    assert specs.format_money(1234) == "12.34"
    assert specs.format_money(5) == "0.05"
    assert specs.format_money(-250) == "-2.50"


def test_value_cents_rounds_half_up_exactly() -> None:
    # 0.025 units at 100 cents is exactly 2.5 cents: half-up gives 3,
    # where binary-float round() would give 2 (banker's rounding).
    assert specs.value_cents(0.025, 100) == 3
    assert specs.value_cents(2.4, 100) == 240
    assert specs.value_cents(0.0, 100) == 0


def test_parse_datetime_assumes_utc_and_converts() -> None:
    parsed = specs.parse_datetime("2026-01-01T03:00:00+03:00", "at")
    assert specs.format_datetime(parsed) == "2026-01-01T00:00:00Z"
    naive = specs.parse_datetime("2026-01-01T00:00:00", "at")
    assert specs.format_datetime(naive) == "2026-01-01T00:00:00Z"


def test_parse_date_rejects_garbage() -> None:
    with pytest.raises(DomainError):
        specs.parse_date("01/02/2026", "on")


def test_parameter_unit_must_match() -> None:
    assert specs.check_parameter_unit("bod5", "mg/L") == ("bod5", "mg/L")
    with pytest.raises(DomainError):
        specs.check_parameter_unit("bod5", "NTU")
    with pytest.raises(DomainError):
        specs.check_parameter_unit("unknown_param", "mg/L")


def test_positive_rejects_zero_negative_and_nan() -> None:
    for bad in (0.0, -1.0, float("nan"), float("inf")):
        with pytest.raises(DomainError):
            specs.require_positive(bad, "flow")


def test_optional_date_range_params() -> None:
    assert specs.optional_date_range(None, None) == (None, None, None, None)
    assert specs.optional_date_range("2026-03-01", None) == ("2026-03-01", "2026-03-01", None, None)
    with pytest.raises(DomainError):
        specs.optional_date_range("2026-03-02", "2026-03-01")


def test_optional_datetime_range_params() -> None:
    params = specs.optional_datetime_range("2026-03-01T03:00:00+03:00", None)
    assert params == ("2026-03-01T00:00:00Z", "2026-03-01T00:00:00Z", None, None)
    with pytest.raises(DomainError):
        specs.optional_datetime_range("2026-03-02T00:00:00Z", "2026-03-01T00:00:00Z")


def test_optional_choice_and_code() -> None:
    assert specs.optional_choice(None, specs.PLANT_STATUSES, "status") is None
    assert specs.optional_choice(" Active ", specs.PLANT_STATUSES, "status") == "active"
    with pytest.raises(DomainError):
        specs.optional_choice("bogus", specs.PLANT_STATUSES, "status")
    assert specs.optional_code(None, "plant") is None
    assert specs.optional_code("", "plant") is None
    assert specs.optional_code("north", "plant") == "NORTH"


def test_require_transition_tables_and_allow_same() -> None:
    table = {"open": ("closed",), "closed": ()}
    specs.require_transition("thing", table, "open", "closed")
    specs.require_transition("thing", table, "open", "open", allow_same=True)
    with pytest.raises(DomainError) as excinfo:
        specs.require_transition("thing", table, "open", "open")
    assert excinfo.value.code == "invalid_transition"
    with pytest.raises(DomainError):
        specs.require_transition("thing", table, "closed", "open")
    with pytest.raises(DomainError):
        specs.require_transition("thing", table, "unknown_state", "open")


def test_code_status_filters_validate_both_halves() -> None:
    filters = specs.code_status_filters(
        "plant_code", "north", "plant", "active", specs.PLANT_STATUSES
    )
    assert filters == {"plant_code": "NORTH", "status": "active"}
    assert specs.code_status_filters(
        "customer_code", None, "customer", None, specs.INVOICE_STATUSES
    ) == {"customer_code": None, "status": None}
    with pytest.raises(DomainError):
        specs.code_status_filters("plant_code", "bad code!", "plant", None, specs.PLANT_STATUSES)
    with pytest.raises(DomainError):
        specs.code_status_filters("plant_code", None, "plant", "bogus", specs.PLANT_STATUSES)
