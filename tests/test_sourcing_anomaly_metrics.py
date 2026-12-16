"""Use-case measure and eligibility tests for SDD 002 deterministic baselines."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.modules.sourcing.anomaly.metrics import (
    delivery_delay_days,
    event_date,
    measure,
    observation_matches_use_case,
    price_deviation,
    response_days,
)
from app.modules.sourcing.anomaly.types import (
    LeadTimeObservation,
    PriceObservation,
    ResponseTimeObservation,
    UseCase,
)


def _price(
    *,
    po_amount: Decimal | None = Decimal("120"),
    quote_amount: Decimal | None = Decimal("100"),
    po_currency: str | None = "USD",
    quote_currency: str | None = "USD",
    ordered_on: date | None = date(2026, 6, 10),
) -> PriceObservation:
    return PriceObservation(
        entity_id="PO-1",
        supplier_id="SUP-1",
        category="CAT-A",
        ordered_on=ordered_on,
        po_amount=po_amount,
        quote_amount=quote_amount,
        po_currency=po_currency,
        quote_currency=quote_currency,
    )


def test_price_deviation_positive_negative_and_zero() -> None:
    assert price_deviation(_price(po_amount=Decimal("120"))) == Decimal("0.2")
    assert price_deviation(_price(po_amount=Decimal("80"))) == Decimal("-0.2")
    assert price_deviation(
        _price(po_amount=Decimal("100"), quote_amount=Decimal("100"))
    ) == Decimal("0")


def test_price_deviation_uses_exact_decimal_arithmetic() -> None:
    result = price_deviation(_price(po_amount=Decimal("4"), quote_amount=Decimal("3")))
    assert result == Decimal("0.3333333333333333333333333333")


def test_price_deviation_excludes_missing_inputs_zero_quote_and_currency_mismatch() -> None:
    assert price_deviation(_price(po_amount=None)) is None
    assert price_deviation(_price(quote_amount=None)) is None
    assert price_deviation(_price(po_amount=Decimal("120"), quote_amount=Decimal("0"))) is None
    assert price_deviation(_price(po_currency=None)) is None
    assert price_deviation(_price(quote_currency=None)) is None
    assert price_deviation(_price(quote_currency="EUR")) is None


def test_price_event_date_is_the_ordered_date() -> None:
    observation = _price(ordered_on=date(2026, 6, 1))
    assert event_date(UseCase.PRICE_DEVIATION, observation) == date(2026, 6, 1)
    assert measure(UseCase.PRICE_DEVIATION, observation) == Decimal("0.2")


def test_lead_time_delay_supports_negative_zero_and_positive() -> None:
    committed = date(2026, 6, 10)
    early = LeadTimeObservation(
        entity_id="DEL-1",
        supplier_id="SUP-1",
        category="CAT-A",
        committed_date=committed,
        delivered_on=date(2026, 6, 8),
    )
    on_time = LeadTimeObservation(
        entity_id="DEL-2",
        supplier_id="SUP-1",
        category="CAT-A",
        committed_date=committed,
        delivered_on=committed,
    )
    late = LeadTimeObservation(
        entity_id="DEL-3",
        supplier_id="SUP-1",
        category="CAT-A",
        committed_date=committed,
        delivered_on=date(2026, 6, 13),
    )

    assert delivery_delay_days(early) == Decimal("-2")
    assert delivery_delay_days(on_time) == Decimal("0")
    assert delivery_delay_days(late) == Decimal("3")
    assert event_date(UseCase.LEAD_TIME, late) == date(2026, 6, 13)
    assert measure(UseCase.LEAD_TIME, late) == Decimal("3")


def test_lead_time_missing_dates_are_ineligible() -> None:
    missing_committed = LeadTimeObservation(
        entity_id="DEL-1",
        supplier_id="SUP-1",
        category="CAT-A",
        committed_date=None,
        delivered_on=date(2026, 6, 10),
    )
    missing_delivered = LeadTimeObservation(
        entity_id="DEL-2",
        supplier_id="SUP-1",
        category="CAT-A",
        committed_date=date(2026, 6, 10),
        delivered_on=None,
    )

    assert delivery_delay_days(missing_committed) is None
    assert delivery_delay_days(missing_delivered) is None
    assert event_date(UseCase.LEAD_TIME, missing_delivered) is None


def test_response_days_supports_fast_zero_and_slow() -> None:
    requested = date(2026, 6, 10)
    fast = ResponseTimeObservation(
        entity_id="QTN-1",
        supplier_id="SUP-1",
        category="CAT-A",
        requested_on=requested,
        quoted_on=date(2026, 6, 8),
    )
    same_day = ResponseTimeObservation(
        entity_id="QTN-2",
        supplier_id="SUP-1",
        category="CAT-A",
        requested_on=requested,
        quoted_on=requested,
    )
    slow = ResponseTimeObservation(
        entity_id="QTN-3",
        supplier_id="SUP-1",
        category="CAT-A",
        requested_on=requested,
        quoted_on=date(2026, 6, 16),
    )

    assert response_days(fast) == Decimal("-2")
    assert response_days(same_day) == Decimal("0")
    assert response_days(slow) == Decimal("6")
    assert event_date(UseCase.RESPONSE_TIME, slow) == date(2026, 6, 16)
    assert measure(UseCase.RESPONSE_TIME, slow) == Decimal("6")


def test_response_missing_dates_are_ineligible() -> None:
    missing_requested = ResponseTimeObservation(
        entity_id="QTN-1",
        supplier_id="SUP-1",
        category="CAT-A",
        requested_on=None,
        quoted_on=date(2026, 6, 10),
    )
    missing_quoted = ResponseTimeObservation(
        entity_id="QTN-2",
        supplier_id="SUP-1",
        category="CAT-A",
        requested_on=date(2026, 6, 10),
        quoted_on=None,
    )

    assert response_days(missing_requested) is None
    assert response_days(missing_quoted) is None
    assert event_date(UseCase.RESPONSE_TIME, missing_quoted) is None


def test_observation_type_must_match_the_use_case() -> None:
    price = _price()
    assert observation_matches_use_case(UseCase.PRICE_DEVIATION, price)
    assert not observation_matches_use_case(UseCase.LEAD_TIME, price)
    assert measure(UseCase.LEAD_TIME, price) is None
    assert event_date(UseCase.RESPONSE_TIME, price) is None
