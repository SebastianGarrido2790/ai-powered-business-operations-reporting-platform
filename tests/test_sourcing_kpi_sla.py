"""SLA case-evaluation tests for SDD 002 Stage 2."""

from datetime import date
from decimal import Decimal
from typing import Any

from support.kpi_cases import (
    PERIOD,
    build_catalog,
    case,
    delivery,
    empty_catalog,
    find,
    inputs,
    purchase_order,
    quote,
    requisition,
    sla_rule,
    supplier,
)

from app.modules.sourcing.config.slas import SlaCatalog
from app.modules.sourcing.kpi import KpiBundle, evaluate


def _supplier_scope(external_id: str) -> dict[str, Any]:
    return {
        "type": "supplier",
        "origin_source_id": "erp_master_data",
        "supplier_external_id": external_id,
    }


def _category_scope(category: str = "IT") -> dict[str, Any]:
    return {"type": "category", "category": category}


def _single_supplier_bundle(
    catalog: SlaCatalog,
    *,
    requisitions: list[dict[str, Any]] | None = None,
    quotes: list[dict[str, Any]] | None = None,
    purchase_orders: list[dict[str, Any]] | None = None,
    deliveries: list[dict[str, Any]] | None = None,
) -> KpiBundle:
    return evaluate(
        inputs(
            suppliers=[supplier()],
            requisitions=requisitions,
            quotes=quotes,
            purchase_orders=purchase_orders,
            deliveries=deliveries,
        ),
        period=PERIOD,
        sla_catalog=catalog,
    )


def test_supplier_rule_takes_precedence_over_category_rule() -> None:
    catalog = build_catalog(
        sla_rule(sla_id="SUP-OTD", metric="OTD_RATE", target="0.5"),
        sla_rule(sla_id="CAT-OTD", scope=_category_scope(), metric="OTD_RATE", target="0.99"),
    )
    bundle = _single_supplier_bundle(
        catalog,
        purchase_orders=[purchase_order()],
        deliveries=[delivery(delivered_on=date(2026, 1, 14))],
    )
    otd = case(bundle, "s1", "OTD_RATE")
    assert otd.rule_id == "SUP-OTD"
    assert otd.status == "COMPLIANT"


def test_effective_window_is_inclusive_of_period_end() -> None:
    catalog = build_catalog(
        sla_rule(
            sla_id="SUP-OTD",
            metric="OTD_RATE",
            target="0.5",
            effective_from="2026-01-31",
            effective_to="2026-01-31",
        )
    )
    bundle = _single_supplier_bundle(
        catalog,
        purchase_orders=[purchase_order()],
        deliveries=[delivery(delivered_on=date(2026, 1, 14))],
    )
    assert case(bundle, "s1", "OTD_RATE").status == "COMPLIANT"


def test_inactive_rule_is_not_applicable() -> None:
    catalog = build_catalog(
        sla_rule(sla_id="SUP-OTD", metric="OTD_RATE", effective_from="2026-02-01")
    )
    bundle = _single_supplier_bundle(catalog)
    assert case(bundle, "s1", "OTD_RATE").status == "NOT_APPLICABLE"


def test_empty_catalog_marks_every_case_not_applicable_and_rate_null() -> None:
    bundle = _single_supplier_bundle(empty_catalog(), purchase_orders=[purchase_order()])
    assert all(case.status == "NOT_APPLICABLE" for case in bundle.sla_evaluations)
    result = find(bundle, "SLA_COMPLIANCE_RATE")
    assert result.value is None
    assert result.denominator == Decimal(0)


def test_rule_without_measurable_rows_is_unmeasurable() -> None:
    catalog = build_catalog(sla_rule(sla_id="SUP-OTD", metric="OTD_RATE", target="0.5"))
    bundle = _single_supplier_bundle(catalog)
    assert case(bundle, "s1", "OTD_RATE").status == "UNMEASURABLE"
    assert find(bundle, "SLA_COMPLIANCE_RATE").value is None


def test_compliance_denominator_excludes_non_measurable_cases() -> None:
    catalog = build_catalog(
        sla_rule(
            sla_id="SUP1-OTD", scope=_supplier_scope("SUP-1"), metric="OTD_RATE", target="0.5"
        ),
        sla_rule(
            sla_id="SUP2-OTD", scope=_supplier_scope("SUP-2"), metric="OTD_RATE", target="0.5"
        ),
    )
    bundle = evaluate(
        inputs(
            suppliers=[
                supplier(id="s1", origin_external_record_id="SUP-1"),
                supplier(id="s2", origin_external_record_id="SUP-2"),
            ],
            purchase_orders=[
                purchase_order(id="p1", supplier_id="s1"),
                purchase_order(id="p2", supplier_id="s2"),
            ],
            deliveries=[
                delivery(id="d1", purchase_order_id="p1", delivered_on=date(2026, 1, 14)),
                delivery(id="d2", purchase_order_id="p2", delivered_on=date(2026, 1, 19)),
            ],
        ),
        period=PERIOD,
        sla_catalog=catalog,
    )
    assert case(bundle, "s1", "OTD_RATE").status == "COMPLIANT"
    assert case(bundle, "s2", "OTD_RATE").status == "BREACH"
    rate = find(bundle, "SLA_COMPLIANCE_RATE")
    assert rate.value == Decimal("0.500000")
    assert rate.denominator == Decimal(2)
    assert find(bundle, "SLA_BREACH_COUNT").value == Decimal(1)
    assert bundle.sla_coverage is not None
    assert bundle.sla_coverage.applicable_case_count == 2
    assert bundle.sla_coverage.breach_case_count == 1
    assert bundle.sla_coverage.not_applicable_case_count == 4


def test_max_lead_time_uses_supplier_quote_maximum() -> None:
    catalog = build_catalog(sla_rule(sla_id="LEAD", metric="MAX_LEAD_TIME_DAYS", target="10"))
    bundle = _single_supplier_bundle(catalog, quotes=[quote(lead_time_days=12)])
    assert case(bundle, "s1", "MAX_LEAD_TIME_DAYS").status == "BREACH"

    bundle = _single_supplier_bundle(catalog, quotes=[quote(lead_time_days=8)])
    assert case(bundle, "s1", "MAX_LEAD_TIME_DAYS").status == "COMPLIANT"


def test_max_quote_response_uses_quoted_minus_requested() -> None:
    catalog = build_catalog(sla_rule(sla_id="RESP", metric="MAX_QUOTE_RESPONSE_DAYS", target="2"))
    bundle = _single_supplier_bundle(
        catalog,
        requisitions=[requisition()],
        quotes=[quote(quoted_on=date(2026, 1, 5))],
    )
    assert case(bundle, "s1", "MAX_QUOTE_RESPONSE_DAYS").status == "BREACH"


def test_each_case_carries_full_supplier_identity() -> None:
    catalog = build_catalog(sla_rule(sla_id="SUP-OTD", metric="OTD_RATE", target="0.5"))
    bundle = _single_supplier_bundle(
        catalog,
        purchase_orders=[purchase_order()],
        deliveries=[delivery(delivered_on=date(2026, 1, 14))],
    )
    item = case(bundle, "s1", "OTD_RATE")
    assert item.origin_source_id == "erp_master_data"
    assert item.supplier_name == "Acme"
