"""Tracking-family KPI tests for SDD 002 Stage 2."""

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
    requisition,
)

from app.modules.sourcing.kpi import KpiBundle, evaluate


def _bundle(
    *,
    suppliers: list[dict[str, Any]] | None = None,
    requisitions: list[dict[str, Any]] | None = None,
    quotes: list[dict[str, Any]] | None = None,
    purchase_orders: list[dict[str, Any]] | None = None,
    deliveries: list[dict[str, Any]] | None = None,
) -> KpiBundle:
    return evaluate(
        inputs(
            suppliers=suppliers,
            requisitions=requisitions,
            quotes=quotes,
            purchase_orders=purchase_orders,
            deliveries=deliveries,
        ),
        period=PERIOD,
        sla_catalog=empty_catalog(),
    )


def test_open_requisitions_count_and_closed_statuses_do_not() -> None:
    bundle = _bundle(
        requisitions=[
            requisition(id="r1", status="OPEN"),
            requisition(id="r2", status="CLOSED"),
        ]
    )
    assert find(bundle, "OPEN_REQUISITION_COUNT").value == Decimal(1)


def test_requisition_anchor_must_fall_in_period() -> None:
    bundle = _bundle(requisitions=[requisition(requested_on=date(2025, 12, 31))])
    assert find(bundle, "OPEN_REQUISITION_COUNT").value == Decimal(0)


def test_unknown_requisition_requires_no_confirmed_po() -> None:
    bundle = _bundle(
        requisitions=[requisition(status=None)],
        purchase_orders=[purchase_order(reconciliation_status="UNRESOLVED")],
    )
    assert find(bundle, "OPEN_REQUISITION_UNKNOWN_COUNT").value == Decimal(1)


def test_unknown_requisition_with_confirmed_po_is_excluded() -> None:
    bundle = _bundle(
        requisitions=[requisition(status=None)],
        purchase_orders=[purchase_order()],
    )
    assert find(bundle, "OPEN_REQUISITION_UNKNOWN_COUNT").value == Decimal(0)


def test_pending_po_statuses_and_closed_exclusion() -> None:
    bundle = _bundle(
        purchase_orders=[
            purchase_order(id="p1", status="OPEN"),
            purchase_order(id="p2", status="PARTIALLY_DELIVERED"),
            purchase_order(id="p3", status="CLOSED"),
            purchase_order(id="p4", status="CANCELLED"),
        ]
    )
    assert find(bundle, "PENDING_PO_COUNT").value == Decimal(2)


def test_unknown_po_requires_no_confirmed_delivery() -> None:
    bundle = _bundle(
        purchase_orders=[purchase_order(status=None)],
        deliveries=[delivery(reconciliation_status="UNRESOLVED")],
    )
    assert find(bundle, "PENDING_PO_UNKNOWN_COUNT").value == Decimal(1)


def test_overdue_boundary_is_strictly_before_cutoff() -> None:
    bundle = _bundle(
        purchase_orders=[
            purchase_order(id="p1", committed_delivery_date=date(2026, 1, 31)),
            purchase_order(id="p2", committed_delivery_date=date(2026, 1, 30)),
        ]
    )
    assert find(bundle, "OVERDUE_PO_COUNT").value == Decimal(1)


def test_missing_anchor_date_is_counted_unmeasurable() -> None:
    bundle = _bundle(purchase_orders=[purchase_order(status="OPEN", ordered_on=None)])
    result = find(bundle, "PENDING_PO_COUNT")
    assert result.value == Decimal(0)
    assert result.excluded_unmeasurable_count == 1
