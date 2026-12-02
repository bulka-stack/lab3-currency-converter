from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from currency_converter.bnm import FetchStatus, parse_bnm_xml
from currency_converter.conversion import convert_currency, format_amount, format_rate
from currency_converter.models import ConversionRequest

FIXTURE = Path(__file__).parent / "fixtures" / "valid_rates.xml"


def _rate_set():
    outcome = parse_bnm_xml(FIXTURE.read_bytes())
    assert outcome.status is FetchStatus.OK
    assert outcome.rate_set is not None
    return outcome.rate_set


def _request(amount: str, source: str, target: str) -> ConversionRequest:
    return ConversionRequest(
        amount=Decimal(amount),
        source_currency=source,
        target_currency=target,
        requested_date=date(2026, 11, 25),
    )


def test_nominal_conversion_works_in_both_directions_between_jpy_and_mdl() -> None:
    rate_set = _rate_set()

    jpy_to_mdl = convert_currency(_request("100", "JPY", "MDL"), rate_set)
    mdl_to_jpy = convert_currency(_request("11.5217", "MDL", "JPY"), rate_set)

    assert jpy_to_mdl.amount_exact == Decimal("11.5217")
    assert jpy_to_mdl.source_to_target_rate_exact == Decimal("0.115217")
    assert mdl_to_jpy.amount_exact == Decimal("100")
    assert mdl_to_jpy.source_to_target_rate_exact == Decimal(1) / Decimal("0.115217")


def test_cross_currency_rates_work_in_both_directions_with_nominal() -> None:
    rate_set = _rate_set()

    eur_to_jpy = convert_currency(_request("1", "EUR", "JPY"), rate_set)
    jpy_to_eur = convert_currency(_request("1", "JPY", "EUR"), rate_set)

    assert eur_to_jpy.amount_exact == Decimal("20.0996") / Decimal("0.115217")
    assert jpy_to_eur.amount_exact == Decimal("0.115217") / Decimal("20.0996")
    assert eur_to_jpy.source_to_target_rate_exact == eur_to_jpy.amount_exact
    assert jpy_to_eur.source_to_target_rate_exact == jpy_to_eur.amount_exact


def test_identity_conversion_does_not_use_a_rate_set() -> None:
    request = _request("12.345", "EUR", "EUR")

    with_rates = convert_currency(request, _rate_set())
    without_rates = convert_currency(request)

    for result in (with_rates, without_rates):
        assert result.amount_exact == Decimal("12.345")
        assert result.source_to_target_rate_exact == Decimal("1")
        assert result.target_to_source_rate_exact == Decimal("1")
        assert result.rate_set is None


def test_display_uses_round_half_up_without_changing_exact_values() -> None:
    assert format_amount(Decimal("1.005")) == "1.01"
    assert format_rate(Decimal("1.23445")) == "1.2345"
    assert format_rate(Decimal("1.23444")) == "1.2344"
