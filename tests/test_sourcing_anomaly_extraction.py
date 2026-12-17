"""Eligibility and mapping tests for curated anomaly observation extraction.

Governed by:
- SDD 003 FR-AP-10, FR-AP-12; plan 1.3; AC-07, AC-08.
- M3 KPI eligibility parity: extraction reuses curated statuses/helpers and
  omits ineligible records without fabricating values or provenance.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from support import analytics_cases

from app.modules.sourcing.analytics.inputs import CuratedInputs, DocumentNumbers
from app.modules.sourcing.anomaly import (
    LeadTimeObservation,
    PriceObservation,
    ResponseTimeObservation,
    UseCase,
)
from app.modules.sourcing.anomaly_runtime.extraction import extract_observations
from app.modules.sourcing.kpi import (
    DeliveryRow,
    KpiInputsSnapshot,
    PurchaseOrderRow,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
)
from app.modules.sourcing.kpi.types import ReconciliationStatus, ValidationStatus

BASE = analytics_cases.inputs()
PERIOD = date(2026, 1, 1)


def _snapshot(
    *,
    suppliers: list[Any] | None = None,
    requisitions: list[Any] | None = None,
    quotes: list[Any] | None = None,
    purchase_orders: list[Any] | None = None,
    deliveries: list[Any] | None = None,
) -> KpiInputsSnapshot:
    base = BASE.snapshot
    return replace(
        base,
        suppliers=base.suppliers if suppliers is None else suppliers,
        requisitions=base.requisitions if requisitions is None else requisitions,
        quotes=base.quotes if quotes is None else quotes,
        purchase_orders=base.purchase_orders if purchase_orders is None else purchase_orders,
        deliveries=base.deliveries if deliveries is None else deliveries,
    )


def _inputs(snapshot: KpiInputsSnapshot | None = None) -> CuratedInputs:
    return replace(BASE, snapshot=BASE.snapshot if snapshot is None else snapshot)


def _numbers_without(entity_type: str, entity_id: str) -> DocumentNumbers:
    origins = dict(BASE.numbers.origin_source_ids)
    origins.pop((entity_type, entity_id))
    return replace(BASE.numbers, origin_source_ids=origins)


def _inputs_with_numbers(numbers: DocumentNumbers) -> CuratedInputs:
    return replace(BASE, numbers=numbers)


def _po(**overrides: Any) -> PurchaseOrderRow:
    return replace(BASE.snapshot.purchase_orders[0], **overrides)


def _quote(**overrides: Any) -> QuoteRow:
    return replace(BASE.snapshot.quotes[0], **overrides)


def _delivery(**overrides: Any) -> DeliveryRow:
    return replace(BASE.snapshot.deliveries[0], **overrides)


def _requisition(**overrides: Any) -> RequisitionRow:
    return replace(BASE.snapshot.requisitions[0], **overrides)


def _supplier(**overrides: Any) -> SupplierRow:
    return replace(BASE.snapshot.suppliers[0], **overrides)


def test_baseline_snapshot_maps_all_three_use_cases_with_lineage() -> None:
    extracted = extract_observations(BASE, PERIOD)

    price = extracted.price_deviation
    lead = extracted.lead_time
    response = extracted.response_time
    assert len(price) == len(lead) == len(response) == 1

    assert isinstance(price[0].observation, PriceObservation)
    assert price[0].observation == PriceObservation(
        entity_id=analytics_cases.PO_ID,
        supplier_id=analytics_cases.SUPPLIER_ID,
        category="IT",
        ordered_on=date(2026, 1, 6),
        po_amount=Decimal("120.0000"),
        quote_amount=Decimal("100.0000"),
        po_currency="EUR",
        quote_currency="EUR",
    )
    assert price[0].origin_source_id == analytics_cases.ORIGIN_SOURCE_ID

    assert isinstance(lead[0].observation, LeadTimeObservation)
    assert lead[0].observation == LeadTimeObservation(
        entity_id=analytics_cases.DELIVERY_ID,
        supplier_id=analytics_cases.SUPPLIER_ID,
        category="IT",
        committed_date=date(2026, 1, 15),
        delivered_on=date(2026, 1, 14),
    )
    assert lead[0].origin_source_id == analytics_cases.ORIGIN_SOURCE_ID

    assert isinstance(response[0].observation, ResponseTimeObservation)
    assert response[0].observation == ResponseTimeObservation(
        entity_id=analytics_cases.QUOTE_ID,
        supplier_id=analytics_cases.SUPPLIER_ID,
        category="IT",
        requested_on=date(2026, 1, 2),
        quoted_on=date(2026, 1, 5),
    )
    assert response[0].origin_source_id == analytics_cases.ORIGIN_SOURCE_ID

    assert extracted.for_use_case(UseCase.PRICE_DEVIATION) == price
    assert extracted.for_use_case(UseCase.LEAD_TIME) == lead
    assert extracted.for_use_case(UseCase.RESPONSE_TIME) == response


@pytest.mark.parametrize(
    "quote",
    [
        {"reconciliation_status": ReconciliationStatus.AMBIGUOUS},
        {"validation_status": ValidationStatus.QUARANTINED},
        {"amount": None},
        {"currency": "usd"},
        {"currency": "US"},
        {"currency": "USDD"},
        {"currency": "U5D"},
        {"currency": "ÜSD"},
        {"currency": None},
        {"requisition_id": None},
        {"supplier_id": None},
    ],
)
def test_price_deviation_excludes_ineligible_or_mismatched_quotes(
    quote: dict[str, object],
) -> None:
    extracted = extract_observations(_inputs(_snapshot(quotes=[_quote(**quote)])), PERIOD)

    assert extracted.price_deviation == ()


def test_price_deviation_requires_exactly_one_matching_quote() -> None:
    no_quotes = extract_observations(_inputs(_snapshot(quotes=[])), PERIOD)
    assert no_quotes.price_deviation == ()

    second_id = "77777777-7777-7777-7777-777777777777"
    duplicate = _quote(id=second_id)
    ambiguous = extract_observations(
        _inputs(_snapshot(quotes=[BASE.snapshot.quotes[0], duplicate])), PERIOD
    )
    assert ambiguous.price_deviation == ()

    mismatched_currency = extract_observations(
        _inputs(_snapshot(quotes=[_quote(currency="USD")])), PERIOD
    )
    assert mismatched_currency.price_deviation == ()


@pytest.mark.parametrize(
    "po",
    [
        {"status": "CANCELLED"},
        {"supplier_id": None},
        {"ordered_on": None},
        {"validation_status": ValidationStatus.QUARANTINED},
        {"reconciliation_status": ReconciliationStatus.UNRESOLVED},
        {"reconciliation_status": ReconciliationStatus.AMBIGUOUS},
        {"requisition_id": None},
        {"requisition_id": "99999999-9999-9999-9999-999999999999"},
        {"total_amount": None},
        {"currency": "eur"},
        {"currency": None},
    ],
)
def test_price_deviation_excludes_ineligible_purchase_orders(po: dict[str, object]) -> None:
    extracted = extract_observations(_inputs(_snapshot(purchase_orders=[_po(**po)])), PERIOD)

    assert extracted.price_deviation == ()


def test_warning_validation_rows_remain_eligible() -> None:
    snapshot = _snapshot(
        purchase_orders=[_po(validation_status=ValidationStatus.WARNING)],
        quotes=[_quote(validation_status=ValidationStatus.WARNING)],
        deliveries=[_delivery(validation_status=ValidationStatus.WARNING)],
    )
    extracted = extract_observations(_inputs(snapshot), PERIOD)

    assert len(extracted.price_deviation) == 1
    assert len(extracted.lead_time) == 1
    assert len(extracted.response_time) == 1


@pytest.mark.parametrize(
    "delivery",
    [
        {"delivered_on": None},
        {"purchase_order_id": None},
        {"purchase_order_id": "99999999-9999-9999-9999-999999999999"},
        {"reconciliation_status": ReconciliationStatus.AMBIGUOUS},
        {"validation_status": ValidationStatus.QUARANTINED},
    ],
)
def test_lead_time_excludes_ineligible_or_unlinked_deliveries(
    delivery: dict[str, object],
) -> None:
    extracted = extract_observations(_inputs(_snapshot(deliveries=[_delivery(**delivery)])), PERIOD)

    assert extracted.lead_time == ()


@pytest.mark.parametrize(
    "po",
    [
        {"committed_delivery_date": None},
        {"ordered_on": None},
        {"supplier_id": None},
    ],
)
def test_lead_time_requires_purchase_order_dates_and_supplier(po: dict[str, object]) -> None:
    extracted = extract_observations(_inputs(_snapshot(purchase_orders=[_po(**po)])), PERIOD)

    assert extracted.lead_time == ()


def test_lead_time_excludes_delivery_before_order_and_accepts_late_eligible_delivery() -> None:
    before_order = _snapshot(
        deliveries=[_delivery(delivered_on=date(2026, 1, 1))],
    )
    assert extract_observations(_inputs(before_order), PERIOD).lead_time == ()

    late = _snapshot(deliveries=[_delivery(delivered_on=date(2026, 1, 20))])
    extracted = extract_observations(_inputs(late), PERIOD)
    assert len(extracted.lead_time) == 1
    late_observation = extracted.lead_time[0].observation
    assert isinstance(late_observation, LeadTimeObservation)
    assert late_observation.delivered_on == date(2026, 1, 20)


@pytest.mark.parametrize(
    "quote",
    [
        {"supplier_id": None},
        {"quoted_on": None},
        {"requisition_id": None},
        {"reconciliation_status": ReconciliationStatus.AMBIGUOUS},
        {"validation_status": ValidationStatus.QUARANTINED},
        {"quoted_on": date(2026, 1, 1)},
    ],
)
def test_response_time_excludes_ineligible_or_incomputable_quotes(
    quote: dict[str, object],
) -> None:
    extracted = extract_observations(_inputs(_snapshot(quotes=[_quote(**quote)])), PERIOD)

    assert extracted.response_time == ()


def test_response_time_requires_existing_requisition_with_requested_date() -> None:
    missing = extract_observations(_inputs(_snapshot(requisitions=[])), PERIOD)
    assert missing.response_time == ()

    no_requested = extract_observations(
        _inputs(_snapshot(requisitions=[_requisition(requested_on=None)])), PERIOD
    )
    assert no_requested.response_time == ()


def test_missing_or_blank_category_maps_to_none_and_is_never_inferred() -> None:
    for suppliers in ([_supplier(category=None)], [_supplier(category="   ")], []):
        extracted = extract_observations(_inputs(_snapshot(suppliers=suppliers)), PERIOD)
        assert extracted.price_deviation[0].observation.category is None
        assert extracted.lead_time[0].observation.category is None
        assert extracted.response_time[0].observation.category is None


def test_missing_or_blank_origin_source_excludes_only_the_affected_row() -> None:
    no_po_origin = extract_observations(
        _inputs_with_numbers(_numbers_without("purchase_order", analytics_cases.PO_ID)),
        PERIOD,
    )
    assert no_po_origin.price_deviation == ()
    assert len(no_po_origin.lead_time) == 1
    assert len(no_po_origin.response_time) == 1

    no_delivery_origin = extract_observations(
        _inputs_with_numbers(_numbers_without("delivery", analytics_cases.DELIVERY_ID)),
        PERIOD,
    )
    assert no_delivery_origin.lead_time == ()
    assert len(no_delivery_origin.price_deviation) == 1
    assert len(no_delivery_origin.response_time) == 1

    no_quote_origin = extract_observations(
        _inputs_with_numbers(_numbers_without("quote", analytics_cases.QUOTE_ID)),
        PERIOD,
    )
    assert no_quote_origin.response_time == ()
    assert len(no_quote_origin.price_deviation) == 1
    assert len(no_quote_origin.lead_time) == 1

    blank_origins = dict(BASE.numbers.origin_source_ids)
    blank_origins[("delivery", analytics_cases.DELIVERY_ID)] = "   "
    blank = extract_observations(
        _inputs_with_numbers(replace(BASE.numbers, origin_source_ids=blank_origins)),
        PERIOD,
    )
    assert blank.lead_time == ()


@pytest.mark.parametrize(
    ("use_case", "event_date", "expected"),
    [
        (UseCase.PRICE_DEVIATION, date(2024, 12, 31), False),
        (UseCase.PRICE_DEVIATION, date(2025, 1, 1), True),
        (UseCase.PRICE_DEVIATION, date(2026, 1, 31), True),
        (UseCase.PRICE_DEVIATION, date(2026, 2, 1), False),
        (UseCase.LEAD_TIME, date(2024, 12, 31), False),
        (UseCase.LEAD_TIME, date(2025, 1, 1), True),
        (UseCase.LEAD_TIME, date(2026, 1, 31), True),
        (UseCase.LEAD_TIME, date(2026, 2, 1), False),
        (UseCase.RESPONSE_TIME, date(2024, 12, 31), False),
        (UseCase.RESPONSE_TIME, date(2025, 1, 1), True),
        (UseCase.RESPONSE_TIME, date(2026, 1, 31), True),
        (UseCase.RESPONSE_TIME, date(2026, 2, 1), False),
    ],
)
def test_observations_cover_the_trailing_baseline_window_and_detection_month(
    use_case: UseCase, event_date: date, expected: bool
) -> None:
    if use_case is UseCase.PRICE_DEVIATION:
        snapshot = _snapshot(purchase_orders=[_po(ordered_on=event_date)])
    elif use_case is UseCase.LEAD_TIME:
        snapshot = _snapshot(
            purchase_orders=[
                _po(
                    ordered_on=date(2024, 1, 1),
                    committed_delivery_date=date(2027, 1, 1),
                )
            ],
            deliveries=[_delivery(delivered_on=event_date)],
        )
    else:
        snapshot = _snapshot(
            requisitions=[_requisition(requested_on=date(2024, 1, 1))],
            quotes=[_quote(quoted_on=event_date)],
        )

    extracted = extract_observations(_inputs(snapshot), PERIOD)

    assert (len(extracted.for_use_case(use_case)) == 1) is expected


def test_non_month_start_period_is_rejected() -> None:
    with pytest.raises(ValueError):
        extract_observations(BASE, date(2026, 1, 2))


def test_observation_ids_are_curated_entity_identifiers() -> None:
    extracted = extract_observations(BASE, PERIOD)
    for item in (*extracted.price_deviation, *extracted.lead_time, *extracted.response_time):
        assert str(uuid.UUID(item.observation.entity_id)) == item.observation.entity_id
