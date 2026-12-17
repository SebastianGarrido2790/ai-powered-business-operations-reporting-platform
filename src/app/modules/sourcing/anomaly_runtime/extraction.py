"""Curated extraction for deterministic anomaly observations.

Governed by:
- SDD 003 FR-AP-10 / plan §1.3: curated eligibility follows existing M3 KPI
  semantics (`kpi.facts` helpers and enum statuses), never a duplicate formula.
- INV-006: reads curated snapshot values passed by the caller; never writes.
- INV-014: each observation carries its curated origin source for evidence.

Only rows eligible for their use case are mapped to the `002` observation
types. Rows lacking required inputs, confirmed links, eligibility status, or a
resolvable origin source are omitted rather than filled with fabricated values.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final, TypeGuard

from app.modules.sourcing.analytics.inputs import CuratedInputs
from app.modules.sourcing.anomaly import (
    LeadTimeObservation,
    Observation,
    PriceObservation,
    ResponseTimeObservation,
    UseCase,
    detection_month_bounds,
    trailing_window,
)
from app.modules.sourcing.kpi.facts import is_eligible, is_on_time, quote_response_days
from app.modules.sourcing.kpi.inputs import (
    DeliveryRow,
    PurchaseOrderRow,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
)
from app.modules.sourcing.kpi.types import ReconciliationStatus

_CANCELLED: Final[str] = "CANCELLED"


@dataclass(frozen=True)
class ExtractedObservation:
    """One eligible observation plus its curated origin source lineage."""

    observation: Observation
    origin_source_id: str


@dataclass(frozen=True)
class ExtractedObservations:
    """Eligible observations grouped by use case for the `002` engine."""

    price_deviation: tuple[ExtractedObservation, ...]
    lead_time: tuple[ExtractedObservation, ...]
    response_time: tuple[ExtractedObservation, ...]

    def for_use_case(self, use_case: UseCase) -> tuple[ExtractedObservation, ...]:
        """Return the observations for one closed use case."""
        if use_case is UseCase.PRICE_DEVIATION:
            return self.price_deviation
        if use_case is UseCase.LEAD_TIME:
            return self.lead_time
        return self.response_time


@dataclass(frozen=True)
class _ExtractionContext:
    suppliers_by_id: Mapping[str, SupplierRow]
    requisitions_by_id: Mapping[str, RequisitionRow]
    origin_source_ids: Mapping[tuple[str, str], str]
    range_start: date
    range_end: date

    def in_scope(self, event_date: date | None) -> bool:
        return event_date is not None and self.range_start <= event_date <= self.range_end

    def category_for(self, supplier_id: str) -> str | None:
        supplier = self.suppliers_by_id.get(supplier_id)
        if supplier is None or supplier.category is None or not supplier.category.strip():
            return None
        return supplier.category

    def origin_for(self, entity_type: str, entity_id: str) -> str | None:
        origin = self.origin_source_ids.get((entity_type, entity_id))
        if origin is None or not origin.strip():
            return None
        return origin


def extract_observations(
    inputs: CuratedInputs,
    detection_period: date,
) -> ExtractedObservations:
    """Map one curated snapshot into eligible `002` observations.

    The observation range is the trailing 12-month baseline window plus the
    detection month. `002` remains responsible for window filtering, measures,
    baselines, and classification.
    """
    if detection_period.day != 1:
        raise ValueError("detection_period must be the first day of a calendar month.")

    snapshot = inputs.snapshot
    trailing = trailing_window(detection_period)
    _, period_end = detection_month_bounds(detection_period)
    context = _ExtractionContext(
        suppliers_by_id={row.id: row for row in snapshot.suppliers},
        requisitions_by_id={row.id: row for row in snapshot.requisitions},
        origin_source_ids=inputs.numbers.origin_source_ids,
        range_start=trailing.start,
        range_end=max(trailing.end, period_end),
    )
    purchase_orders_by_id = {row.id: row for row in snapshot.purchase_orders}

    return ExtractedObservations(
        price_deviation=_price_deviation_observations(
            snapshot.quotes, snapshot.purchase_orders, context
        ),
        lead_time=_lead_time_observations(snapshot.deliveries, purchase_orders_by_id, context),
        response_time=_response_time_observations(snapshot.quotes, context),
    )


def _price_deviation_observations(
    quotes: Sequence[QuoteRow],
    purchase_orders: Sequence[PurchaseOrderRow],
    context: _ExtractionContext,
) -> tuple[ExtractedObservation, ...]:
    eligible_quotes: dict[tuple[str, str, str], list[QuoteRow]] = defaultdict(list)
    for quote in sorted(quotes, key=lambda row: row.id):
        currency = quote.currency
        if (
            quote.requisition_id is None
            or quote.supplier_id is None
            or not _valid_currency(currency)
            or quote.amount is None
            or quote.reconciliation_status is not ReconciliationStatus.CONFIRMED
            or not is_eligible(quote.validation_status)
        ):
            continue
        eligible_quotes[(quote.requisition_id, quote.supplier_id, currency)].append(quote)

    results: list[ExtractedObservation] = []
    for po in sorted(purchase_orders, key=lambda row: row.id):
        if not _eligible_purchase_order(po, context.requisitions_by_id):
            continue
        if (
            po.supplier_id is None
            or po.requisition_id is None
            or po.ordered_on is None
            or po.total_amount is None
            or po.currency is None
        ):
            continue
        if not context.in_scope(po.ordered_on):
            continue
        matches = eligible_quotes.get((po.requisition_id, po.supplier_id, po.currency), [])
        if len(matches) != 1:
            continue
        quote = matches[0]
        if quote.amount is None or quote.currency is None:
            continue
        origin = context.origin_for("purchase_order", po.id)
        if origin is None:
            continue
        results.append(
            ExtractedObservation(
                observation=PriceObservation(
                    entity_id=po.id,
                    supplier_id=po.supplier_id,
                    category=context.category_for(po.supplier_id),
                    ordered_on=po.ordered_on,
                    po_amount=po.total_amount,
                    quote_amount=quote.amount,
                    po_currency=po.currency,
                    quote_currency=quote.currency,
                ),
                origin_source_id=origin,
            )
        )
    return tuple(results)


def _lead_time_observations(
    deliveries: Sequence[DeliveryRow],
    purchase_orders_by_id: Mapping[str, PurchaseOrderRow],
    context: _ExtractionContext,
) -> tuple[ExtractedObservation, ...]:
    results: list[ExtractedObservation] = []
    for delivery in sorted(deliveries, key=lambda row: row.id):
        if delivery.purchase_order_id is None or delivery.delivered_on is None:
            continue
        po = purchase_orders_by_id.get(delivery.purchase_order_id)
        if po is None:
            continue
        if delivery.reconciliation_status is not ReconciliationStatus.CONFIRMED or not is_eligible(
            delivery.validation_status
        ):
            continue
        if po.supplier_id is None or po.committed_delivery_date is None or po.ordered_on is None:
            continue
        if is_on_time(delivery.delivered_on, po.committed_delivery_date, po.ordered_on) is None:
            continue
        if not context.in_scope(delivery.delivered_on):
            continue
        origin = context.origin_for("delivery", delivery.id)
        if origin is None:
            continue
        results.append(
            ExtractedObservation(
                observation=LeadTimeObservation(
                    entity_id=delivery.id,
                    supplier_id=po.supplier_id,
                    category=context.category_for(po.supplier_id),
                    committed_date=po.committed_delivery_date,
                    delivered_on=delivery.delivered_on,
                ),
                origin_source_id=origin,
            )
        )
    return tuple(results)


def _response_time_observations(
    quotes: Sequence[QuoteRow],
    context: _ExtractionContext,
) -> tuple[ExtractedObservation, ...]:
    results: list[ExtractedObservation] = []
    for quote in sorted(quotes, key=lambda row: row.id):
        if (
            quote.supplier_id is None
            or quote.quoted_on is None
            or quote.requisition_id is None
            or quote.reconciliation_status is not ReconciliationStatus.CONFIRMED
            or not is_eligible(quote.validation_status)
        ):
            continue
        requisition = context.requisitions_by_id.get(quote.requisition_id)
        if requisition is None or requisition.requested_on is None:
            continue
        if quote_response_days(quote.quoted_on, requisition.requested_on) is None:
            continue
        if not context.in_scope(quote.quoted_on):
            continue
        origin = context.origin_for("quote", quote.id)
        if origin is None:
            continue
        results.append(
            ExtractedObservation(
                observation=ResponseTimeObservation(
                    entity_id=quote.id,
                    supplier_id=quote.supplier_id,
                    category=context.category_for(quote.supplier_id),
                    requested_on=requisition.requested_on,
                    quoted_on=quote.quoted_on,
                ),
                origin_source_id=origin,
            )
        )
    return tuple(results)


def _eligible_purchase_order(
    po: PurchaseOrderRow,
    requisitions_by_id: Mapping[str, RequisitionRow],
) -> bool:
    if po.status == _CANCELLED:
        return False
    if po.supplier_id is None or po.requisition_id is None:
        return False
    if po.requisition_id not in requisitions_by_id:
        return False
    if po.reconciliation_status is not ReconciliationStatus.CONFIRMED:
        return False
    if not is_eligible(po.validation_status):
        return False
    return _valid_currency(po.currency)


def _valid_currency(currency: str | None) -> TypeGuard[str]:
    """ISO 4217 shape: three uppercase ASCII letters. No conversion or default."""
    return (
        currency is not None
        and len(currency) == 3
        and currency.isascii()
        and currency.isalpha()
        and currency.isupper()
    )


__all__ = [
    "ExtractedObservation",
    "ExtractedObservations",
    "extract_observations",
]
