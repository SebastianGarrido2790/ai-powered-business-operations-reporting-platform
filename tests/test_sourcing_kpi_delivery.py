"""Delivery-family KPI tests for SDD 002 Stage 2."""

from datetime import date
from decimal import Decimal
from typing import Any

from support.kpi_cases import (
    PERIOD,
    delivery,
    empty_catalog,
    find,
    inputs,
    purchase_order,
)

from app.modules.sourcing.kpi import KpiBundle, evaluate


def _bundle(*deliveries: dict[str, Any], po: dict[str, Any] | None = None) -> KpiBundle:
    return evaluate(
        inputs(purchase_orders=[po or purchase_order()], deliveries=list(deliveries)),
        period=PERIOD,
        sla_catalog=empty_catalog(),
    )


def test_on_time_boundary_counts_as_on_time() -> None:
    bundle = _bundle(delivery(delivered_on=date(2026, 1, 15)))
    result = find(bundle, "OTD_RATE")
    assert result.value == Decimal("1.000000")
    assert result.numerator == Decimal(1)
    assert result.denominator == Decimal(1)


def test_late_delivery_is_not_on_time_and_is_counted() -> None:
    bundle = _bundle(delivery(delivered_on=date(2026, 1, 19)))
    assert find(bundle, "OTD_RATE").value == Decimal("0.000000")
    assert find(bundle, "LATE_DELIVERY_COUNT").value == Decimal(1)
    assert find(bundle, "AVG_DELIVERY_DELAY_DAYS").value == Decimal("4.00")


def test_multiple_deliveries_per_po_are_evaluated_independently() -> None:
    bundle = _bundle(
        delivery(id="d1", delivered_on=date(2026, 1, 15)),
        delivery(id="d2", delivered_on=date(2026, 1, 19)),
    )
    result = find(bundle, "OTD_RATE")
    assert result.numerator == Decimal(1)
    assert result.denominator == Decimal(2)
    assert result.value == Decimal("0.500000")


def test_missing_required_date_is_unmeasurable_not_zero() -> None:
    bundle = _bundle(delivery(delivered_on=None))
    result = find(bundle, "OTD_RATE")
    assert result.value is None
    assert result.denominator == Decimal(0)
    assert result.excluded_unmeasurable_count == 1


def test_negative_chronology_is_excluded() -> None:
    po = purchase_order(ordered_on=date(2026, 1, 20))
    bundle = _bundle(delivery(delivered_on=date(2026, 1, 10)), po=po)
    result = find(bundle, "OTD_RATE")
    assert result.value is None
    assert result.excluded_unmeasurable_count == 1


def test_warning_rows_are_included_and_counted() -> None:
    bundle = _bundle(delivery(validation_status="WARNING"))
    result = find(bundle, "OTD_RATE")
    assert result.denominator == Decimal(1)
    assert result.warning_included_count == 1


def test_average_lead_time_uses_ordered_to_delivered_days() -> None:
    bundle = _bundle(delivery(delivered_on=date(2026, 1, 14)))
    result = find(bundle, "AVG_LEAD_TIME_DAYS")
    assert result.value == Decimal("8.00")
    assert result.numerator == Decimal(8)
    assert result.denominator == Decimal(1)


def test_unresolved_po_link_is_counted_as_unlinked() -> None:
    bundle = _bundle(delivery(reconciliation_status="UNRESOLVED"))
    result = find(bundle, "OTD_RATE")
    assert result.value is None
    assert result.unlinked_count == 1
