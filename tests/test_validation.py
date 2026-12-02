from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from currency_converter.validation import (
    AmountError,
    DateError,
    ParsedAmount,
    ParsedDate,
    parse_amount,
    parse_date,
)


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "letters",
        "0",
        "0.00",
        "-1",
        "1e3",
        "١٢",
        "１２",
        "1,000.00",
        "1.000,00",
    ],
)
def test_rejects_invalid_amounts_and_non_ascii_digits(raw: str) -> None:
    result = parse_amount(raw)

    assert isinstance(result, AmountError)
    assert result.message


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1.25", Decimal("1.25")), ("1,25", Decimal("1.25")), ("1000", Decimal("1000"))],
)
def test_parses_positive_amounts(raw: str, expected: Decimal) -> None:
    result = parse_amount(raw)

    assert isinstance(result, ParsedAmount)
    assert result.value == expected


def test_empty_date_means_today() -> None:
    result = parse_date("")

    assert isinstance(result, ParsedDate)
    assert result.value == date.today()


def test_accepts_lower_and_upper_date_boundaries() -> None:
    lower = parse_date("01.01.1994")
    tomorrow_value = date.today() + timedelta(days=1)
    upper = parse_date(tomorrow_value.strftime("%d.%m.%Y"))

    assert isinstance(lower, ParsedDate)
    assert lower.value == date(1994, 1, 1)
    assert isinstance(upper, ParsedDate)
    assert upper.value == tomorrow_value


@pytest.mark.parametrize(
    "raw",
    [
        "31.12.1993",
        (date.today() + timedelta(days=2)).strftime("%d.%m.%Y"),
        "not-a-date",
    ],
)
def test_rejects_out_of_range_or_malformed_dates(raw: str) -> None:
    result = parse_date(raw)

    assert isinstance(result, DateError)
    assert result.message
