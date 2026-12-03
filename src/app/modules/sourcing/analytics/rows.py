"""Pure row builders from SDD 002 results and curated rows.

Governed by:
- SDD 003 §3.3 / plan §1.8: every derived or rule-bearing value comes from SDD
  002; this module only maps values into column dictionaries.
- SDD 003 §4: dimension, fact, and aggregate shapes, with one cutoff and one
  refresh run on every row.
- INV-006: builders are pure and never read or write curated state.

Supplier-period delivery rollups aggregate the already-derived fact fields
(`is_on_time`, `lead_time_days`, `delay_days`) with plain arithmetic. They add
no eligibility test; the helper-defined `None` marks an unmeasurable row. The
rollup population is therefore the fact population, which the verification
record must restate when comparing against global SDD 002 KPIs.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.modules.sourcing.config.slas import SlaCatalog, SlaMetric
from app.modules.sourcing.kpi import KpiBundle, KpiContractError, KpiInputsSnapshot, SlaEvaluation
from app.modules.sourcing.kpi.facts import (
    delay_days,
    is_on_time,
    is_overdue,
    is_pending,
    lead_time_days,
    quote_response_days,
)

from .inputs import DocumentNumbers, QuarantinedRecord

_FOUR_DP = Decimal("0.0001")
_OTD = SlaMetric.OTD_RATE.value
_MAX_LEAD = SlaMetric.MAX_LEAD_TIME_DAYS.value
_MAX_QUOTE_RESPONSE = SlaMetric.MAX_QUOTE_RESPONSE_DAYS.value
_NOT_APPLICABLE = "NOT_APPLICABLE"

Row = dict[str, Any]


@dataclass
class _DeliveryStats:
    otd_denominator: int = 0
    otd_on_time: int = 0
    lead_total: int = 0
    lead_count: int = 0
    delay_total: int = 0
    delay_count: int = 0


def build_snapshot_rows(
    *,
    snapshot: KpiInputsSnapshot,
    numbers: DocumentNumbers,
    quarantined_records: Sequence[QuarantinedRecord],
    catalog: SlaCatalog,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
    monthly: Sequence[KpiBundle],
    cumulative: KpiBundle,
) -> dict[str, list[Row]]:
    """Build every analytical row for one refresh snapshot."""
    suppliers = sorted(snapshot.suppliers, key=lambda row: row.id)
    requisitions = sorted(snapshot.requisitions, key=lambda row: row.id)
    quotes = sorted(snapshot.quotes, key=lambda row: row.id)
    purchase_orders = sorted(snapshot.purchase_orders, key=lambda row: row.id)
    deliveries = sorted(snapshot.deliveries, key=lambda row: row.id)

    supplier_by_id = {supplier.id: supplier for supplier in suppliers}
    po_by_id = {po.id: po for po in purchase_orders}
    requested_on_by_requisition = {
        requisition.id: requisition.requested_on for requisition in requisitions
    }
    otd_status = _otd_status_by_supplier_month(monthly)

    dimension_rows = _dimension_rows(
        suppliers,
        catalog=catalog,
        refresh_run_id=refresh_run_id,
        cutoff=cutoff,
    )

    requisition_rows = [
        _requisition_row(
            row,
            number=numbers.requisitions.get(row.id),
            needed_by=numbers.needed_by.get(row.id),
            origin_source_id=numbers.origin_source_id("requisition", row.id),
            refresh_run_id=refresh_run_id,
            cutoff=cutoff,
        )
        for row in requisitions
    ]
    quote_rows = [
        _quote_row(
            row,
            number=numbers.quotes.get(row.id),
            requested_on=requested_on_by_requisition.get(row.requisition_id)
            if row.requisition_id is not None
            else None,
            origin_source_id=numbers.origin_source_id("quote", row.id),
            refresh_run_id=refresh_run_id,
            cutoff=cutoff,
        )
        for row in quotes
    ]
    purchase_order_rows = [
        _purchase_order_row(
            row,
            number=numbers.purchase_orders.get(row.id),
            origin_source_id=numbers.origin_source_id("purchase_order", row.id),
            refresh_run_id=refresh_run_id,
            cutoff=cutoff,
        )
        for row in purchase_orders
    ]

    delivery_rows: list[Row] = []
    for row in deliveries:
        purchase_order = (
            po_by_id.get(row.purchase_order_id) if row.purchase_order_id is not None else None
        )
        sla_status = _NOT_APPLICABLE
        anchor_month = _month_start(row.delivered_on)
        if (
            purchase_order is not None
            and purchase_order.supplier_id is not None
            and anchor_month is not None
        ):
            sla_status = otd_status.get(
                (purchase_order.supplier_id, anchor_month),
                _NOT_APPLICABLE,
            )
        fact_row = _delivery_row(
            row,
            number=numbers.deliveries.get(row.id),
            purchase_order=purchase_order,
            sla_status=sla_status,
            origin_source_id=numbers.origin_source_id("delivery", row.id),
            refresh_run_id=refresh_run_id,
            cutoff=cutoff,
        )
        delivery_rows.append(fact_row)

    kpi_rows: list[Row] = []
    sla_rows: list[Row] = []
    performance_rows: list[Row] = []
    for period_kind, bundle in _periods(monthly, cumulative):
        kpi_rows.extend(
            _kpi_rows(
                bundle,
                period_kind=period_kind,
                refresh_run_id=refresh_run_id,
                cutoff=cutoff,
            )
        )
        sla_rows.extend(
            _sla_rows(
                bundle,
                period_kind=period_kind,
                catalog=catalog,
                refresh_run_id=refresh_run_id,
                cutoff=cutoff,
            )
        )
        performance_rows.extend(
            _performance_rows(
                bundle,
                period_kind=period_kind,
                suppliers=supplier_by_id,
                delivery_stats=_delivery_stats_for_period(
                    delivery_rows,
                    po_by_id=po_by_id,
                    period_start=bundle.period_start,
                    period_end=bundle.period_end,
                ),
                catalog=catalog,
                refresh_run_id=refresh_run_id,
                cutoff=cutoff,
            )
        )

    return {
        "dim_suppliers": dimension_rows,
        "fact_requisitions": requisition_rows,
        "fact_quotes": quote_rows,
        "fact_purchase_orders": purchase_order_rows,
        "fact_deliveries": delivery_rows,
        "fact_quarantined_records": [
            {
                "source_record_id": _uuid(row.id, "quarantined_record.id"),
                "refresh_run_id": refresh_run_id,
                "data_cutoff_at": cutoff,
                "entity_type": row.entity_type,
                "received_at": row.received_at,
            }
            for row in sorted(quarantined_records, key=lambda item: (item.received_at, item.id))
        ],
        "agg_operational_kpis": kpi_rows,
        "agg_supplier_performance": performance_rows,
        "agg_sla_compliance": sla_rows,
        "agg_operational_risks": [
            _risk_row(
                cumulative,
                catalog=catalog,
                refresh_run_id=refresh_run_id,
                cutoff=cutoff,
            )
        ],
    }


def _periods(
    monthly: Sequence[KpiBundle],
    cumulative: KpiBundle,
) -> list[tuple[str, KpiBundle]]:
    periods: list[tuple[str, KpiBundle]] = [("MONTH", bundle) for bundle in monthly]
    periods.append(("CUMULATIVE", cumulative))
    return periods


def _otd_status_by_supplier_month(monthly: Sequence[KpiBundle]) -> dict[tuple[str, date], str]:
    statuses: dict[tuple[str, date], str] = {}
    for bundle in monthly:
        for case in bundle.sla_evaluations:
            if case.metric == _OTD:
                statuses[(case.supplier_id, bundle.period_start)] = case.status
    return statuses


def _dimension_rows(
    suppliers: Sequence[Any],
    *,
    catalog: SlaCatalog,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
) -> list[Row]:
    rows: list[Row] = []
    cutoff_date = cutoff.date()
    for supplier in suppliers:
        coverage = sorted(
            metric.value
            for metric in (
                SlaMetric.OTD_RATE,
                SlaMetric.MAX_LEAD_TIME_DAYS,
                SlaMetric.MAX_QUOTE_RESPONSE_DAYS,
            )
            if catalog.resolve(
                as_of=cutoff_date,
                metric=metric,
                origin_source_id=supplier.origin_source_id,
                supplier_external_id=supplier.origin_external_record_id,
                category=supplier.category,
            )
            is not None
        )
        rows.append(
            {
                "id": _uuid(supplier.id, "supplier.id"),
                "refresh_run_id": refresh_run_id,
                "data_cutoff_at": cutoff,
                "name": supplier.name,
                "country": supplier.country,
                "category": supplier.category,
                "origin_source_id": supplier.origin_source_id,
                "origin_external_record_id": supplier.origin_external_record_id,
                "validation_status": supplier.validation_status.value,
                "reconciliation_status": supplier.reconciliation_status.value,
                "sla_coverage": coverage,
            }
        )
    return rows


def _requisition_row(
    row: Any,
    *,
    number: str | None,
    needed_by: date | None,
    origin_source_id: str,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
) -> Row:
    return {
        "id": _uuid(row.id, "requisition.id"),
        "refresh_run_id": refresh_run_id,
        "data_cutoff_at": cutoff,
        "period_month": _month_start(row.requested_on),
        "requisition_number": number,
        "supplier_id": _uuid_optional(row.supplier_id),
        "requested_on": row.requested_on,
        "needed_by": needed_by,
        "status": row.status,
        "origin_source_id": origin_source_id,
        "reconciliation_status": row.reconciliation_status.value,
        "validation_status": row.validation_status.value,
    }


def _quote_row(
    row: Any,
    *,
    number: str | None,
    requested_on: date | None,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
    origin_source_id: str,
) -> Row:
    return {
        "id": _uuid(row.id, "quote.id"),
        "refresh_run_id": refresh_run_id,
        "data_cutoff_at": cutoff,
        "period_month": _month_start(row.quoted_on),
        "quote_number": number,
        "supplier_id": _uuid_optional(row.supplier_id),
        "requisition_id": _uuid_optional(row.requisition_id),
        "quoted_on": row.quoted_on,
        "quoted_lead_time_days": row.lead_time_days,
        "amount": row.amount,
        "currency": row.currency,
        "quote_response_days": quote_response_days(row.quoted_on, requested_on),
        "origin_source_id": origin_source_id,
        "reconciliation_status": row.reconciliation_status.value,
        "validation_status": row.validation_status.value,
    }


def _purchase_order_row(
    row: Any,
    *,
    number: str | None,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
    origin_source_id: str,
) -> Row:
    return {
        "id": _uuid(row.id, "purchase_order.id"),
        "refresh_run_id": refresh_run_id,
        "data_cutoff_at": cutoff,
        "period_month": _month_start(row.ordered_on),
        "purchase_order_number": number,
        "supplier_id": _uuid_optional(row.supplier_id),
        "requisition_id": _uuid_optional(row.requisition_id),
        "ordered_on": row.ordered_on,
        "committed_delivery_date": row.committed_delivery_date,
        "status": row.status,
        "total_amount": row.total_amount,
        "currency": row.currency,
        "is_pending": is_pending(row.status),
        "is_overdue": is_overdue(row.status, row.committed_delivery_date, cutoff.date()),
        "origin_source_id": origin_source_id,
        "reconciliation_status": row.reconciliation_status.value,
        "validation_status": row.validation_status.value,
    }


def _delivery_row(
    row: Any,
    *,
    number: str | None,
    purchase_order: Any,
    sla_status: str,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
    origin_source_id: str,
) -> Row:
    ordered_on = None if purchase_order is None else purchase_order.ordered_on
    committed = None if purchase_order is None else purchase_order.committed_delivery_date
    return {
        "id": _uuid(row.id, "delivery.id"),
        "refresh_run_id": refresh_run_id,
        "data_cutoff_at": cutoff,
        "period_month": _month_start(row.delivered_on),
        "delivery_number": number,
        "purchase_order_id": _uuid_optional(row.purchase_order_id),
        "delivered_on": row.delivered_on,
        "is_on_time": is_on_time(row.delivered_on, committed, ordered_on),
        "lead_time_days": lead_time_days(row.delivered_on, ordered_on),
        "delay_days": delay_days(row.delivered_on, committed, ordered_on),
        "sla_status": sla_status,
        "origin_source_id": origin_source_id,
        "reconciliation_status": row.reconciliation_status.value,
        "validation_status": row.validation_status.value,
    }


def _accumulate_delivery_stats(stats: _DeliveryStats, row: Mapping[str, Any]) -> None:
    if row["is_on_time"] is not None:
        stats.otd_denominator += 1
        if row["is_on_time"]:
            stats.otd_on_time += 1
    if row["lead_time_days"] is not None:
        stats.lead_total += int(row["lead_time_days"])
        stats.lead_count += 1
    if row["delay_days"] is not None and int(row["delay_days"]) > 0:
        stats.delay_total += int(row["delay_days"])
        stats.delay_count += 1


def _delivery_stats_for_period(
    rows: Sequence[Mapping[str, Any]],
    *,
    po_by_id: Mapping[str, Any],
    period_start: date,
    period_end: date,
) -> dict[str, _DeliveryStats]:
    """Aggregate only stored derived delivery facts anchored in this period."""
    stats_by_supplier: dict[str, _DeliveryStats] = {}
    for row in rows:
        delivered_on = row["delivered_on"]
        if delivered_on is None or not period_start <= delivered_on <= period_end:
            continue
        purchase_order_id = row["purchase_order_id"]
        purchase_order = po_by_id.get(str(purchase_order_id)) if purchase_order_id else None
        supplier_id = None if purchase_order is None else purchase_order.supplier_id
        if supplier_id is None:
            continue
        _accumulate_delivery_stats(
            stats_by_supplier.setdefault(supplier_id, _DeliveryStats()),
            row,
        )
    return stats_by_supplier


def build_supplier_performance_rows_from_facts(
    *,
    bundle: KpiBundle,
    suppliers: Mapping[str, Any],
    purchase_orders: Mapping[str, Any],
    delivery_facts: Sequence[Mapping[str, Any]],
    catalog: SlaCatalog,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
    period_kind: str,
) -> list[Row]:
    """Build supplier performance using stored SDD 002-derived delivery facts.

    This shared projection is used by Stage 3 persistence and custom-period
    reports. It applies no additional eligibility test; only positive stored
    delay values contribute to the late-delivery mean.
    """
    return _performance_rows(
        bundle,
        period_kind=period_kind,
        suppliers=suppliers,
        delivery_stats=_delivery_stats_for_period(
            delivery_facts,
            po_by_id=purchase_orders,
            period_start=bundle.period_start,
            period_end=bundle.period_end,
        ),
        catalog=catalog,
        refresh_run_id=refresh_run_id,
        cutoff=cutoff,
    )


def _kpi_rows(
    bundle: KpiBundle,
    *,
    period_kind: str,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
) -> list[Row]:
    rows: list[Row] = []
    for result in bundle.results:
        rows.append(
            {
                "refresh_run_id": refresh_run_id,
                "data_cutoff_at": cutoff,
                "period_kind": period_kind,
                "period_start": bundle.period_start,
                "period_end": bundle.period_end,
                "kpi_code": result.kpi_code,
                "kpi_catalog_version": result.kpi_catalog_version,
                "supplier_id": _uuid_optional(result.supplier_id),
                "origin_source_id": result.origin_source_id,
                "supplier_name": result.supplier_name,
                "currency": result.currency,
                "value": result.value,
                "numerator": result.numerator,
                "denominator": result.denominator,
                "eligible_count": result.eligible_count,
                "excluded_unmeasurable_count": result.excluded_unmeasurable_count,
                "unlinked_count": result.unlinked_count,
                "warning_included_count": result.warning_included_count,
                "evidence_entity_ids": _uuid_list(result.evidence_entity_ids),
                "evidence_truncated": result.evidence_truncated,
            }
        )
    return rows


def _sla_rows(
    bundle: KpiBundle,
    *,
    period_kind: str,
    catalog: SlaCatalog,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
) -> list[Row]:
    rules = {rule.sla_id: rule for rule in catalog.rules}
    rows: list[Row] = []
    for case in bundle.sla_evaluations:
        rule = rules.get(case.rule_id) if case.rule_id is not None else None
        rows.append(
            {
                "refresh_run_id": refresh_run_id,
                "data_cutoff_at": cutoff,
                "period_kind": period_kind,
                "period_start": bundle.period_start,
                "period_end": bundle.period_end,
                "supplier_id": _uuid(case.supplier_id, "sla.supplier_id"),
                "origin_source_id": case.origin_source_id,
                "supplier_name": case.supplier_name,
                "metric": case.metric,
                "sla_id": case.rule_id,
                "rule_scope_type": None if rule is None else rule.scope.type,
                "target": case.target,
                "effective_from": case.effective_from,
                "effective_to": case.effective_to,
                "sla_status": case.status,
                "case_value": case.numerator,
                "numerator": case.numerator,
                "denominator": case.denominator,
                "eligible_count": case.eligible_count,
                "unmeasurable_count": 1 if case.status == "UNMEASURABLE" else 0,
                "not_applicable_count": 1 if case.status == _NOT_APPLICABLE else 0,
                "evidence_entity_ids": _uuid_list(case.evidence_entity_ids),
                "evidence_truncated": case.evidence_truncated,
                "sla_catalog_version": catalog.resolved_version,
                "sla_config_hash": catalog.catalog_hash,
            }
        )
    return rows


def _performance_rows(
    bundle: KpiBundle,
    *,
    period_kind: str,
    suppliers: Mapping[str, Any],
    delivery_stats: Mapping[str, _DeliveryStats],
    catalog: SlaCatalog,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
) -> list[Row]:
    quote_response = {
        result.supplier_id: result.value
        for result in bundle.results
        if result.kpi_code == "AVG_QUOTE_RESPONSE_DAYS" and result.supplier_id is not None
    }
    spend: dict[str, dict[str, str]] = {}
    for result in bundle.results:
        if (
            result.kpi_code == "PO_SPEND_BY_CURRENCY"
            and result.supplier_id is not None
            and result.currency is not None
            and result.value is not None
        ):
            spend.setdefault(result.supplier_id, {})[result.currency] = _decimal_text(result.value)

    sla_counts = _sla_counts(bundle.sla_evaluations)
    rows: list[Row] = []
    for supplier_id in sorted(suppliers):
        supplier = suppliers[supplier_id]
        stats = delivery_stats.get(supplier_id, _DeliveryStats())
        counts = sla_counts.get(
            supplier_id, {"COMPLIANT": 0, "BREACH": 0, "UNMEASURABLE": 0, "NOT_APPLICABLE": 0}
        )
        compliant = counts["COMPLIANT"]
        breach = counts["BREACH"]
        rows.append(
            {
                "refresh_run_id": refresh_run_id,
                "data_cutoff_at": cutoff,
                "period_kind": period_kind,
                "period_start": bundle.period_start,
                "period_end": bundle.period_end,
                "supplier_id": _uuid(supplier_id, "supplier.id"),
                "origin_source_id": supplier.origin_source_id,
                "supplier_name": supplier.name,
                "otd_rate": _ratio(stats.otd_on_time, stats.otd_denominator),
                "average_lead_time_days": _average(stats.lead_total, stats.lead_count),
                "average_delay_days": _average(stats.delay_total, stats.delay_count),
                "average_quote_response_days": quote_response.get(supplier_id),
                "spend_by_currency": spend.get(supplier_id, {}),
                "sla_applicable_case_count": compliant + breach,
                "sla_compliant_case_count": compliant,
                "sla_breach_case_count": breach,
                "sla_unmeasurable_case_count": counts["UNMEASURABLE"],
                "sla_not_applicable_case_count": counts[_NOT_APPLICABLE],
                "kpi_catalog_version": bundle.catalog_version,
                "sla_catalog_version": catalog.resolved_version,
                "sla_config_hash": catalog.catalog_hash,
            }
        )
    return rows


def _sla_counts(cases: Sequence[SlaEvaluation]) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    for case in cases:
        item = counts.setdefault(
            case.supplier_id,
            {"COMPLIANT": 0, "BREACH": 0, "UNMEASURABLE": 0, _NOT_APPLICABLE: 0},
        )
        item[case.status] = item.get(case.status, 0) + 1
    return counts


def _risk_row(
    bundle: KpiBundle,
    *,
    catalog: SlaCatalog,
    refresh_run_id: uuid.UUID,
    cutoff: datetime,
) -> Row:
    summary = bundle.risk_summary
    if summary is None:
        raise KpiContractError(
            code="ANALYTICS_RISK_MISSING",
            message="SDD 002 did not produce an operational risk summary.",
        )
    return {
        "refresh_run_id": refresh_run_id,
        "data_cutoff_at": cutoff,
        "period_kind": "CUMULATIVE",
        "period_start": summary.period_start,
        "period_end": summary.period_end,
        "late_delivery_count": summary.late_delivery_count,
        "overdue_po_count": summary.overdue_po_count,
        "sla_breach_count": summary.sla_breach_count,
        "quarantined_source_record_count": summary.quarantined_source_record_count,
        "warning_curated_row_count": summary.warning_curated_row_count,
        "unresolved_link_count": summary.unresolved_link_count,
        "ambiguous_link_count": summary.ambiguous_link_count,
        "late_delivery_evidence": _uuid_list(summary.late_delivery_evidence),
        "overdue_po_evidence": _uuid_list(summary.overdue_po_evidence),
        "sla_breach_evidence": _uuid_list(summary.sla_breach_evidence),
        "quarantined_evidence": _uuid_list(summary.quarantined_evidence),
        "warning_evidence": _uuid_list(summary.warning_evidence),
        "unresolved_evidence": _uuid_list(summary.unresolved_evidence),
        "ambiguous_evidence": _uuid_list(summary.ambiguous_evidence),
        "late_delivery_evidence_truncated": summary.late_delivery_evidence_truncated,
        "overdue_po_evidence_truncated": summary.overdue_po_evidence_truncated,
        "sla_breach_evidence_truncated": summary.sla_breach_evidence_truncated,
        "quarantined_evidence_truncated": summary.quarantined_evidence_truncated,
        "warning_evidence_truncated": summary.warning_evidence_truncated,
        "unresolved_evidence_truncated": summary.unresolved_evidence_truncated,
        "ambiguous_evidence_truncated": summary.ambiguous_evidence_truncated,
        "kpi_catalog_version": bundle.catalog_version,
        "sla_catalog_version": catalog.resolved_version,
        "sla_config_hash": catalog.catalog_hash,
    }


def _ratio(numerator: int, denominator: int) -> Decimal | None:
    if denominator == 0:
        return None
    return (Decimal(numerator) / Decimal(denominator)).quantize(_FOUR_DP, rounding=ROUND_HALF_UP)


def _average(total: int, count: int) -> Decimal | None:
    if count == 0:
        return None
    return (Decimal(total) / Decimal(count)).quantize(_FOUR_DP, rounding=ROUND_HALF_UP)


def _decimal_text(value: Decimal) -> str:
    return format(value.quantize(_FOUR_DP, rounding=ROUND_HALF_UP), "f")


def _month_start(value: date | None) -> date | None:
    return None if value is None else date(value.year, value.month, 1)


def _uuid(value: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError) as exc:
        raise KpiContractError(
            code="ANALYTICS_INVALID_IDENTIFIER",
            message=f"Analytical field {field!r} is not a UUID.",
        ) from exc


def _uuid_optional(value: str | None) -> uuid.UUID | None:
    return None if value is None else _uuid(value, "identifier")


def _uuid_list(values: Sequence[str]) -> list[uuid.UUID]:
    return [_uuid(value, "evidence_entity_id") for value in values]


__all__ = ["build_snapshot_rows", "build_supplier_performance_rows_from_facts"]
