from __future__ import annotations

import importlib
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

import currency_converter.cache as cache
from currency_converter.bnm import FetchStatus, parse_bnm_xml
from currency_converter.models import RateSet

FIXTURE = Path(__file__).parent / "fixtures" / "valid_rates.xml"


@pytest.fixture
def appdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    return tmp_path


def _rate_set() -> RateSet:
    outcome = parse_bnm_xml(FIXTURE.read_bytes())
    assert outcome.status is FetchStatus.OK
    assert outcome.rate_set is not None
    return outcome.rate_set


def test_cache_round_trip_survives_module_reload(appdata: Path) -> None:
    parsed = parse_bnm_xml(
        FIXTURE.read_bytes(),
        fetched_at_utc=datetime(2026, 11, 25, 12, 34, 56, tzinfo=timezone.utc),
    )
    assert parsed.status is FetchStatus.OK
    assert parsed.rate_set is not None
    expected = parsed.rate_set

    assert cache.save_cached_rates(expected) is None
    cache_module_after_restart = importlib.reload(cache)
    loaded, error = cache_module_after_restart.load_cached_rates()

    assert error is None
    assert loaded is not None
    assert loaded.rate_date == expected.rate_date
    assert loaded.fetched_at_utc == expected.fetched_at_utc
    assert loaded.source == expected.source
    assert loaded.quotes == expected.quotes
    assert (appdata / "CurrencyConverterBNM" / "rates.json").is_file()


def test_corrupt_cache_is_reported_as_missing(appdata: Path) -> None:
    cache_path = appdata / "CurrencyConverterBNM" / "rates.json"
    cache_path.parent.mkdir(parents=True)
    cache_path.write_text("{not valid json", encoding="utf-8")

    loaded, error = cache.load_cached_rates()

    assert loaded is None
    assert error
    assert "повреждены" in error


def test_cache_write_uses_atomic_replace_in_same_directory(
    appdata: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_replace = cache.os.replace
    replacements: list[tuple[Path, Path]] = []

    def tracked_replace(source: str, destination: str) -> None:
        source_path = Path(source)
        destination_path = Path(destination)
        replacements.append((source_path, destination_path))
        real_replace(source, destination)

    monkeypatch.setattr(cache.os, "replace", tracked_replace)

    assert cache.save_cached_rates(_rate_set()) is None

    assert len(replacements) == 1
    source, destination = replacements[0]
    assert source.parent == destination.parent
    assert destination == appdata / "CurrencyConverterBNM" / "rates.json"


def test_empty_rate_set_does_not_replace_existing_cache(appdata: Path) -> None:
    assert cache.save_cached_rates(_rate_set()) is None
    cache_path = appdata / "CurrencyConverterBNM" / "rates.json"
    original = cache_path.read_bytes()
    empty = RateSet(
        rate_date=date(2026, 11, 26),
        fetched_at_utc=datetime(2026, 11, 26, tzinfo=timezone.utc),
        source="Национальный банк Молдовы",
        quotes={},
    )

    assert cache.save_cached_rates(empty) is None
    assert cache_path.read_bytes() == original
