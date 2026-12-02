from __future__ import annotations

from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from io import BytesIO

import pytest

from currency_converter.bnm import FetchStatus, fetch_rates_for_date, parse_bnm_xml

FIXTURES = Path(__file__).parent / "fixtures"


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def test_parses_valid_rates_and_preserves_numeric_code_text() -> None:
    outcome = parse_bnm_xml(_fixture("valid_rates.xml"))

    assert outcome.status is FetchStatus.OK
    assert outcome.rate_set is not None
    assert outcome.rate_set.rate_date == date(2026, 11, 25)
    assert outcome.rate_set.quotes["AUD"].numeric_code == "036"
    assert outcome.rate_set.quotes["JPY"].nominal.as_tuple().exponent == 0
    assert outcome.rate_set.quotes["JPY"].value_mdl.as_tuple().exponent == -4


def test_skips_broken_entries_and_keeps_valid_siblings() -> None:
    outcome = parse_bnm_xml(_fixture("partially_broken_rates.xml"))

    assert outcome.status is FetchStatus.OK
    assert outcome.rate_set is not None
    assert set(outcome.rate_set.quotes) == {"EUR"}


def test_empty_valcurs_is_a_date_miss() -> None:
    outcome = parse_bnm_xml(_fixture("empty_rates.xml"))

    assert outcome.status is FetchStatus.DATE_MISS
    assert outcome.rate_set is None


@pytest.mark.parametrize("name", ["malformed_rates.xml", "html_error.html"])
def test_malformed_xml_and_html_are_source_errors(name: str) -> None:
    outcome = parse_bnm_xml(_fixture(name))

    assert outcome.status is FetchStatus.SOURCE_ERROR
    assert outcome.error_message
    assert outcome.rate_set is None


def test_response_with_entries_but_no_usable_quotes_is_source_error() -> None:
    payload = b"""\
    <ValCurs Date="25.11.2026">
      <Valute>
        <NumCode>392</NumCode><CharCode>JPY</CharCode><Nominal>0</Nominal>
        <Name>Japanese Yen</Name><Value>11.5217</Value>
      </Valute>
    </ValCurs>
    """

    outcome = parse_bnm_xml(payload)

    assert outcome.status is FetchStatus.SOURCE_ERROR
    assert outcome.rate_set is None


def test_empty_body_http_404_is_a_date_miss() -> None:
    def opener(_request: object, *, timeout: float) -> object:
        assert timeout == 10
        raise HTTPError(
            "https://example.invalid/rates",
            404,
            "Not Found",
            {},
            BytesIO(b" \r\n"),
        )

    outcome = fetch_rates_for_date(date(2026, 11, 25), opener=opener)

    assert outcome.status is FetchStatus.DATE_MISS
    assert outcome.rate_set is None


@pytest.mark.parametrize(
    ("status_code", "body"),
    [(404, b"<html>not empty</html>"), (500, b"")],
)
def test_other_http_errors_are_source_errors(status_code: int, body: bytes) -> None:
    def opener(_request: object, *, timeout: float) -> object:
        raise HTTPError(
            "https://example.invalid/rates",
            status_code,
            "HTTP failure",
            {},
            BytesIO(body),
        )

    outcome = fetch_rates_for_date(date(2026, 11, 25), opener=opener)

    assert outcome.status is FetchStatus.SOURCE_ERROR
    assert outcome.error_message
