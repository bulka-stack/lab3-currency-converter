from __future__ import annotations

from io import BytesIO
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse

import pytest

from currency_converter.bnm import (
    FetchOutcome,
    FetchStatus,
    fetch_rates_for_date,
    parse_bnm_xml,
)
from currency_converter.models import ConversionRequest, RateSet
from currency_converter.service import RateService, ServiceStatus

FIXTURE = Path(__file__).parent / "fixtures" / "valid_rates.xml"
EMPTY_FIXTURE = Path(__file__).parent / "fixtures" / "empty_rates.xml"
HTML_FIXTURE = Path(__file__).parent / "fixtures" / "html_error.html"


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self, limit: int) -> bytes:
        return self._body[:limit]


@pytest.fixture
def appdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return tmp_path


def _rate_set(rate_date: date | None = None) -> RateSet:
    outcome = parse_bnm_xml(FIXTURE.read_bytes())
    assert outcome.status is FetchStatus.OK
    assert outcome.rate_set is not None
    if rate_date is None or rate_date == outcome.rate_set.rate_date:
        return outcome.rate_set
    return RateSet(
        rate_date=rate_date,
        fetched_at_utc=datetime(2026, 11, 25, tzinfo=timezone.utc),
        source=outcome.rate_set.source,
        quotes=outcome.rate_set.quotes,
    )


def _request(
    requested_date: date,
    source_currency: str = "JPY",
    target_currency: str = "MDL",
) -> ConversionRequest:
    return ConversionRequest(
        amount=Decimal("100"),
        source_currency=source_currency,
        target_currency=target_currency,
        requested_date=requested_date,
    )


def _miss() -> FetchOutcome:
    return FetchOutcome(status=FetchStatus.DATE_MISS)


def _source_error() -> FetchOutcome:
    return FetchOutcome(
        status=FetchStatus.SOURCE_ERROR,
        error_message="Источник недоступен.",
    )


def test_falls_back_one_day_at_a_time_to_nearest_usable_rate(appdata: Path) -> None:
    requested = date(2026, 11, 27)
    calls: list[date] = []

    def fake_opener(request: object, *, timeout: float) -> FakeResponse:
        assert timeout == 10
        url = urlparse(request.full_url)
        candidate_text = parse_qs(url.query)["date"][0]
        if candidate_text == "27.11.2026":
            return FakeResponse(EMPTY_FIXTURE.read_bytes())
        if candidate_text == "26.11.2026":
            raise HTTPError(
                request.full_url,
                404,
                "Not Found",
                {},
                BytesIO(b" \r\n"),
            )
        if candidate_text == "25.11.2026":
            return FakeResponse(FIXTURE.read_bytes())
        pytest.fail(f"unexpected requested date: {candidate_text}")

    def fake_fetcher(candidate: date) -> FetchOutcome:
        calls.append(candidate)
        return fetch_rates_for_date(candidate, opener=fake_opener)

    outcome = RateService(fetcher=fake_fetcher).convert(_request(requested))

    assert calls == [
        date(2026, 11, 27),
        date(2026, 11, 26),
        date(2026, 11, 25),
    ]
    assert outcome.status is ServiceStatus.SUCCESS
    assert outcome.result is not None
    assert outcome.result.rate_set is not None
    assert outcome.result.rate_set.rate_date == date(2026, 11, 25)
    assert outcome.result.used_earlier_date


def test_stops_after_requested_date_plus_ten_preceding_dates(appdata: Path) -> None:
    requested = date(2026, 11, 28)
    calls: list[date] = []

    def fake_fetcher(candidate: date) -> FetchOutcome:
        calls.append(candidate)
        return _miss()

    outcome = RateService(fetcher=fake_fetcher).convert(_request(requested))

    assert calls == [requested - timedelta(days=offset) for offset in range(11)]
    assert outcome.status is ServiceStatus.FAILURE


def test_source_error_stops_date_search_and_offers_saved_rates(
    appdata: Path,
) -> None:
    from currency_converter.cache import save_cached_rates

    saved = _rate_set(date(2026, 11, 20))
    assert save_cached_rates(saved) is None
    requested = date(2026, 11, 28)
    calls: list[date] = []

    def fake_fetcher(candidate: date) -> FetchOutcome:
        calls.append(candidate)
        return _source_error()

    outcome = RateService(fetcher=fake_fetcher).convert(_request(requested))

    assert calls == [requested]
    assert outcome.status is ServiceStatus.OFFER_CACHED
    assert outcome.cached_rate_set == saved
    assert outcome.error_message


def test_source_error_without_cache_returns_default_currencies(appdata: Path) -> None:
    calls: list[date] = []

    def fake_fetcher(candidate: date) -> FetchOutcome:
        calls.append(candidate)
        return _source_error()

    outcome = RateService(fetcher=fake_fetcher).convert(_request(date(2026, 11, 28)))

    assert calls == [date(2026, 11, 28)]
    assert outcome.status is ServiceStatus.FAILURE
    assert outcome.available_currencies == (
        "MDL",
        "USD",
        "EUR",
        "RUB",
        "RON",
        "UAH",
        "GBP",
        "CHF",
        "TRY",
        "JPY",
        "CNY",
    )


@pytest.mark.parametrize(
    ("status_code", "body"),
    [(404, b"<html>not empty</html>"), (503, b"")],
)
def test_http_source_errors_stop_date_search(
    appdata: Path,
    status_code: int,
    body: bytes,
) -> None:
    calls: list[str] = []

    def fake_opener(request: object, *, timeout: float) -> FakeResponse:
        calls.append(request.full_url)
        raise HTTPError(request.full_url, status_code, "HTTP failure", {}, BytesIO(body))

    outcome = RateService(
        fetcher=lambda candidate: fetch_rates_for_date(candidate, opener=fake_opener)
    ).convert(_request(date(2026, 11, 28)))

    assert len(calls) == 1
    assert outcome.status is ServiceStatus.FAILURE
    assert outcome.error_message


def test_html_and_network_errors_are_offline_source_failures(appdata: Path) -> None:
    html_calls: list[date] = []

    def html_opener(_request: object, *, timeout: float) -> FakeResponse:
        assert timeout == 10
        return FakeResponse(HTML_FIXTURE.read_bytes())

    def html_fetcher(candidate: date) -> FetchOutcome:
        html_calls.append(candidate)
        return fetch_rates_for_date(candidate, opener=html_opener)

    html_outcome = RateService(fetcher=html_fetcher).convert(
        _request(date(2026, 11, 28))
    )

    assert html_calls == [date(2026, 11, 28)]
    assert html_outcome.status is ServiceStatus.FAILURE

    network_calls: list[date] = []

    def offline_opener(_request: object, *, timeout: float) -> FakeResponse:
        raise URLError("offline test")

    def offline_fetcher(candidate: date) -> FetchOutcome:
        network_calls.append(candidate)
        return fetch_rates_for_date(candidate, opener=offline_opener)

    network_outcome = RateService(fetcher=offline_fetcher).convert(
        _request(date(2026, 11, 28))
    )

    assert network_calls == [date(2026, 11, 28)]
    assert network_outcome.status is ServiceStatus.FAILURE


def test_explicitly_approved_cached_set_is_identified_in_result() -> None:
    rate_set = _rate_set()
    service = RateService(fetcher=lambda _date: pytest.fail("unexpected fetch"))

    outcome = service.convert_with_rate_set(
        _request(date(2026, 11, 28)),
        rate_set,
        used_cached_rates=True,
    )

    assert outcome.status is ServiceStatus.SUCCESS
    assert outcome.result is not None
    assert outcome.result.used_cached_rates
    assert outcome.result.rate_set is rate_set


def test_identity_conversion_does_not_call_rate_fetcher() -> None:
    service = RateService(fetcher=lambda _date: pytest.fail("identity must not fetch"))

    outcome = service.convert(_request(date(2026, 11, 28), "EUR", "EUR"))

    assert outcome.status is ServiceStatus.SUCCESS
    assert outcome.result is not None
    assert outcome.result.amount_exact == Decimal("100")
    assert outcome.result.rate_set is None
