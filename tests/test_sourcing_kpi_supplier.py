"""Supplier-family KPI tests for SDD 002 Stage 2."""

from decimal import Decimal
from time import perf_counter
from typing import Any

from support.kpi_cases import (
    PERIOD,
    empty_catalog,
    find,
    inputs,
    purchase_order,
    quote,
    requisition,
)

from app.modules.sourcing.kpi import KpiBundle, evaluate


def _bundle(
    *,
    requisitions: list[dict[str, Any]] | None = None,
    quotes: list[dict[str, Any]] | None = None,
    purchase_orders: list[dict[str, Any]] | None = None,
) -> KpiBundle:
    return evaluate(
        inputs(
            requisitions=requisitions,
            quotes=quotes,
            purchase_orders=purchase_orders,
        ),
        period=PERIOD,
        sla_catalog=empty_catalog(),
    )


def test_average_quote_response_uses_requested_to_quoted_days() -> None:
    bundle = _bundle(requisitions=[requisition()], quotes=[quote()])
    result = find(bundle, "AVG_QUOTE_RESPONSE_DAYS", supplier_id="s1")
    assert result.value == Decimal("3.00")
    assert result.numerator == Decimal(3)
    assert result.denominator == Decimal(1)


def test_spend_is_partitioned_by_currency_without_cross_currency_totals() -> None:
    bundle = _bundle(
        purchase_orders=[
            purchase_order(id="p1", total_amount=Decimal("100.00"), currency="EUR"),
            purchase_order(id="p2", total_amount=Decimal("120.00"), currency="EUR"),
            purchase_order(id="p3", total_amount=Decimal("50.00"), currency="USD"),
        ]
    )
    eur = find(bundle, "PO_SPEND_BY_CURRENCY", supplier_id="s1", currency="EUR")
    usd = find(bundle, "PO_SPEND_BY_CURRENCY", supplier_id="s1", currency="USD")
    assert eur.value == Decimal("220.0000")
    assert eur.eligible_count == 2
    assert usd.value == Decimal("50.0000")
    spends = [r for r in bundle.results if r.kpi_code == "PO_SPEND_BY_CURRENCY"]
    assert len(spends) == 2


def test_price_variance_with_exactly_one_matching_quote() -> None:
    bundle = _bundle(
        requisitions=[requisition()],
        quotes=[quote()],
        purchase_orders=[purchase_order(total_amount=Decimal("120.00"))],
    )
    result = find(bundle, "QUOTE_TO_PO_PRICE_VARIANCE", supplier_id="s1", currency="EUR")
    assert result.value == Decimal("0.200000")
    assert result.numerator == Decimal("20.00")
    assert result.denominator == Decimal("100.00")


def test_price_variance_with_zero_quotes_is_unmeasurable() -> None:
    bundle = _bundle(requisitions=[requisition()], purchase_orders=[purchase_order()])
    result = find(bundle, "QUOTE_TO_PO_PRICE_VARIANCE", supplier_id="s1", currency="EUR")
    assert result.value is None
    assert result.excluded_unmeasurable_count == 1


def test_price_variance_with_two_matching_quotes_is_unmeasurable() -> None:
    bundle = _bundle(
        requisitions=[requisition()],
        quotes=[quote(id="q1"), quote(id="q2")],
        purchase_orders=[purchase_order()],
    )
    result = find(bundle, "QUOTE_TO_PO_PRICE_VARIANCE", supplier_id="s1", currency="EUR")
    assert result.value is None
    assert result.excluded_unmeasurable_count == 1


def test_price_variance_requires_matching_currency() -> None:
    bundle = _bundle(
        requisitions=[requisition()],
        quotes=[quote(currency="USD")],
        purchase_orders=[purchase_order(currency="EUR")],
    )
    result = find(bundle, "QUOTE_TO_PO_PRICE_VARIANCE", supplier_id="s1", currency="EUR")
    assert result.value is None
    assert result.excluded_unmeasurable_count == 1


def test_cancelled_pos_are_excluded_from_spend_and_variance() -> None:
    bundle = _bundle(purchase_orders=[purchase_order(status="CANCELLED")])
    assert [r for r in bundle.results if r.kpi_code == "PO_SPEND_BY_CURRENCY"] == []
    assert [r for r in bundle.results if r.kpi_code == "QUOTE_TO_PO_PRICE_VARIANCE"] == []


def test_price_variance_ignores_quotes_for_another_supplier() -> None:
    bundle = _bundle(
        requisitions=[requisition()],
        quotes=[quote(supplier_id="s2")],
        purchase_orders=[purchase_order()],
    )
    result = find(bundle, "QUOTE_TO_PO_PRICE_VARIANCE", supplier_id="s1", currency="EUR")
    assert result.value is None
    assert result.excluded_unmeasurable_count == 1


def test_price_variance_match_is_indexed_by_link_key() -> None:
    """A large snapshot must not scan every quote for every purchase order."""
    count = 15_000
    requisitions = [requisition(id=f"r{index}") for index in range(count)]
    quotes = [quote(id=f"q{index}", requisition_id=f"r{index}") for index in range(count)]
    purchase_orders = [
        purchase_order(id=f"p{index}", requisition_id=f"r{index}") for index in range(count)
    ]

    started = perf_counter()
    bundle = _bundle(
        requisitions=requisitions,
        quotes=quotes,
        purchase_orders=purchase_orders,
    )
    elapsed = perf_counter() - started

    result = find(bundle, "QUOTE_TO_PO_PRICE_VARIANCE", supplier_id="s1", currency="EUR")
    assert result.eligible_count == count
    assert elapsed < 10


def test_unresolved_requisition_link_is_counted_unlinked() -> None:
    bundle = _bundle(
        requisitions=[requisition()],
        quotes=[quote()],
        purchase_orders=[purchase_order(reconciliation_status="UNRESOLVED")],
    )
    result = find(bundle, "QUOTE_TO_PO_PRICE_VARIANCE", supplier_id="s1", currency="EUR")
    assert result.value is None
    assert result.unlinked_count == 1
