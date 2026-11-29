"""SLA case evaluation — delegated to SDD 001 ``SlaCatalog.resolve``.

Governed by:
- M3-D03: deterministic code owns formulas.
- M3-D05.2: read-only operational risk indicators only.
- SDD 001: supplier-over-category precedence, inclusive windows, NOT_APPLICABLE semantics.
- INV-006: analytical outputs never write back to curated state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..config.slas import SlaCatalog, SlaMetric, SlaRule
from .facts import is_eligible, quote_response_days
from .inputs import KpiInputsSnapshot, SupplierRow
from .types import (
    Period,
    ReconciliationStatus,
    SlaEvaluation,
    ValidationStatus,
)

EVIDENCE_CAP = 200


@dataclass
class _Population:
    """Accumulated measurable and excluded rows for one SLA case."""

    numerator: Decimal | None = None
    denominator: Decimal | None = None
    eligible_count: int = 0
    exclusion_count: int = 0
    unlinked_count: int = 0
    warning_count: int = 0
    evidence: list[str] = field(default_factory=list)


def evaluate_sla_cases(
    inputs: KpiInputsSnapshot,
    *,
    period: Period,
    catalog: SlaCatalog,
) -> list[SlaEvaluation]:
    """Build one case per (supplier, metric, period) through SDD 001's resolver."""
    cases: list[SlaEvaluation] = []
    suppliers = sorted(inputs.suppliers, key=lambda row: row.id)
    for supplier in suppliers:
        for metric in (
            SlaMetric.OTD_RATE,
            SlaMetric.MAX_LEAD_TIME_DAYS,
            SlaMetric.MAX_QUOTE_RESPONSE_DAYS,
        ):
            rule = catalog.resolve(
                as_of=period.end,
                metric=metric,
                origin_source_id=supplier.origin_source_id,
                supplier_external_id=supplier.origin_external_record_id,
                category=supplier.category,
            )
            if rule is None:
                cases.append(_not_applicable(supplier, metric))
                continue
            cases.append(_evaluate_case(inputs, supplier, metric, rule, period))
    return cases


def _not_applicable(supplier: SupplierRow, metric: SlaMetric) -> SlaEvaluation:
    return SlaEvaluation(
        supplier_id=supplier.id,
        metric=metric.value,
        status="NOT_APPLICABLE",
        origin_source_id=supplier.origin_source_id,
        supplier_name=supplier.name,
        target=None,
        rule_id=None,
        effective_from=None,
        effective_to=None,
        numerator=None,
        denominator=None,
        eligible_count=0,
        exclusion_count=0,
        warning_count=0,
        evidence_entity_ids=[],
        evidence_truncated=False,
    )


def _evaluate_case(
    inputs: KpiInputsSnapshot,
    supplier: SupplierRow,
    metric: SlaMetric,
    rule: SlaRule,
    period: Period,
) -> SlaEvaluation:
    if metric is SlaMetric.OTD_RATE:
        population = _supplier_otd(inputs, supplier.id, period)
        status = _otd_status(population, rule.target)
    elif metric is SlaMetric.MAX_LEAD_TIME_DAYS:
        population = _supplier_max_lead_time(inputs, supplier.id, period)
        status = _max_status(population, rule.target)
    else:
        population = _supplier_max_quote_response(inputs, supplier.id, period)
        status = _max_status(population, rule.target)

    evidence, truncated = _bounded(population.evidence)
    return SlaEvaluation(
        supplier_id=supplier.id,
        metric=metric.value,
        status=status,
        origin_source_id=supplier.origin_source_id,
        supplier_name=supplier.name,
        target=rule.target,
        rule_id=rule.sla_id,
        effective_from=rule.effective_from,
        effective_to=rule.effective_to,
        numerator=population.numerator,
        denominator=population.denominator,
        eligible_count=population.eligible_count,
        exclusion_count=population.exclusion_count + population.unlinked_count,
        warning_count=population.warning_count,
        evidence_entity_ids=evidence,
        evidence_truncated=truncated,
    )


def _otd_status(population: _Population, target: Decimal) -> str:
    if population.denominator is None or population.denominator == 0:
        return "UNMEASURABLE"
    assert population.numerator is not None
    return "COMPLIANT" if population.numerator >= target * population.denominator else "BREACH"


def _max_status(population: _Population, target: Decimal) -> str:
    if population.numerator is None:
        return "UNMEASURABLE"
    return "COMPLIANT" if population.numerator <= target else "BREACH"


def _supplier_otd(inputs: KpiInputsSnapshot, supplier_id: str, period: Period) -> _Population:
    """Supplier-scoped OTD rate using the same delivery grain as the KPI result."""
    population = _Population()
    po_by_id = {po.id: po for po in inputs.purchase_orders}
    on_time_count = 0
    for delivery in inputs.deliveries:
        po = (
            po_by_id.get(delivery.purchase_order_id)
            if delivery.purchase_order_id is not None
            else None
        )
        if po is None or po.supplier_id != supplier_id:
            continue
        if delivery.delivered_on is None:
            population.exclusion_count += 1
            continue
        if not (period.start <= delivery.delivered_on <= period.end):
            continue
        if delivery.reconciliation_status is not ReconciliationStatus.CONFIRMED:
            population.unlinked_count += 1
            continue
        if not is_eligible(delivery.validation_status):
            population.exclusion_count += 1
            continue
        if po.committed_delivery_date is None or po.ordered_on is None:
            population.exclusion_count += 1
            continue
        if delivery.delivered_on < po.ordered_on:
            population.exclusion_count += 1
            continue
        population.eligible_count += 1
        population.evidence.append(delivery.id)
        if delivery.validation_status is ValidationStatus.WARNING:
            population.warning_count += 1
        if delivery.delivered_on <= po.committed_delivery_date:
            on_time_count += 1
    population.numerator = Decimal(on_time_count)
    population.denominator = Decimal(population.eligible_count)
    return population


def _supplier_max_lead_time(
    inputs: KpiInputsSnapshot, supplier_id: str, period: Period
) -> _Population:
    population = _Population()
    values: list[int] = []
    for quote in inputs.quotes:
        if quote.supplier_id != supplier_id:
            continue
        if quote.quoted_on is None:
            population.exclusion_count += 1
            continue
        if not (period.start <= quote.quoted_on <= period.end):
            continue
        if not is_eligible(quote.validation_status):
            population.exclusion_count += 1
            continue
        if quote.lead_time_days is None:
            population.exclusion_count += 1
            continue
        values.append(quote.lead_time_days)
        population.evidence.append(quote.id)
        if quote.validation_status is ValidationStatus.WARNING:
            population.warning_count += 1
    population.eligible_count = len(values)
    population.numerator = Decimal(max(values)) if values else None
    population.denominator = None
    return population


def _supplier_max_quote_response(
    inputs: KpiInputsSnapshot, supplier_id: str, period: Period
) -> _Population:
    population = _Population()
    requisitions = {req.id: req for req in inputs.requisitions}
    values: list[int] = []
    for quote in inputs.quotes:
        if quote.supplier_id != supplier_id:
            continue
        if quote.quoted_on is None:
            population.exclusion_count += 1
            continue
        if not (period.start <= quote.quoted_on <= period.end):
            continue
        if (
            quote.requisition_id is None
            or quote.reconciliation_status is not ReconciliationStatus.CONFIRMED
        ):
            population.unlinked_count += 1
            continue
        requisition = requisitions.get(quote.requisition_id)
        if requisition is None:
            population.unlinked_count += 1
            continue
        if not is_eligible(quote.validation_status):
            population.exclusion_count += 1
            continue
        response = quote_response_days(quote.quoted_on, requisition.requested_on)
        if response is None:
            population.exclusion_count += 1
            continue
        values.append(response)
        population.evidence.append(quote.id)
        if quote.validation_status is ValidationStatus.WARNING:
            population.warning_count += 1
    population.eligible_count = len(values)
    population.numerator = Decimal(max(values)) if values else None
    population.denominator = None
    return population


def _bounded(ids: list[str]) -> tuple[list[str], bool]:
    ordered = sorted(set(ids))
    return ordered[:EVIDENCE_CAP], len(ordered) > EVIDENCE_CAP


__all__ = ["SlaMetric", "evaluate_sla_cases"]
