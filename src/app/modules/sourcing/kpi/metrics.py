"""KPI calculators — pure, deterministic, order-independent.

Governed by:
- FR-KPI-01..07: KPI calculation half.
- MVP-05: KPI calculation half.
- FR-REP-03: deterministic risk inputs.
- M3-D03.1: eligibility, warning inclusion, exclusion counts, multi-currency.
- INV-010: exact Decimal arithmetic, no floats, no clock/network/filesystem.
- No database writes, no session access, no route, no worker, no exception lifecycle.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, localcontext

from ..config.slas import SlaCatalog
from .errors import KpiContractError
from .facts import (
    delay_days,
    is_eligible,
    is_on_time,
    is_overdue,
    is_pending,
    lead_time_days,
    quote_response_days,
)
from .inputs import DeliveryRow, KpiInputsSnapshot, PurchaseOrderRow, QuoteRow
from .risk import assemble_risk_summary
from .sla import evaluate_sla_cases
from .types import (
    DataQualitySummary,
    KpiBundle,
    KpiResult,
    OperationalRiskSummary,
    Period,
    QualitySnapshot,
    ReconciliationStatus,
    SlaCoverage,
    SlaEvaluation,
    ValidationStatus,
)

RATES_QUANTUM = Decimal("0.000001")
DAY_AVERAGE_QUANTUM = Decimal("0.01")
MONEY_QUANTUM = Decimal("0.0001")
DIVISION_PRECISION = 28
EVIDENCE_CAP = 200


# ----------------------------------------------------------------------
# Shared numeric and evidence helpers
# ----------------------------------------------------------------------
def _quantize(value: Decimal, quantum: Decimal) -> Decimal:
    """Round once, at the final value."""
    return value.quantize(quantum, rounding="ROUND_HALF_UP")


def _rate(numerator: Decimal, denominator: Decimal) -> Decimal | None:
    """Return None when the denominator is zero; otherwise the exact ratio."""
    if denominator == 0:
        return None
    with localcontext() as ctx:
        ctx.prec = DIVISION_PRECISION
        return _quantize(numerator / denominator, RATES_QUANTUM)


def _day_average(numerator: Decimal, denominator: int) -> Decimal | None:
    """Mean, 2 dp; None when no rows are eligible."""
    if denominator == 0:
        return None
    with localcontext() as ctx:
        ctx.prec = DIVISION_PRECISION
        return _quantize(numerator / Decimal(denominator), DAY_AVERAGE_QUANTUM)


def _money_sum(total: Decimal) -> Decimal:
    return _quantize(total, MONEY_QUANTUM)


def _evidence(ids: Sequence[str], *, cap: int = EVIDENCE_CAP) -> tuple[list[str], bool]:
    """Sorted ascending, capped; returns (ids, truncated)."""
    ordered = sorted(set(ids))
    return ordered[:cap], len(ordered) > cap


def _valid_currency(currency: str | None) -> bool:
    """ISO 4217 shape: three uppercase ASCII letters. No conversion or default."""
    return (
        currency is not None
        and len(currency) == 3
        and currency.isascii()
        and currency.isalpha()
        and currency.isupper()
    )


def _in_period(value: date, period: Period) -> bool:
    return period.start <= value <= period.end


def _validate_period(period: Period) -> None:
    """Reject an inconsistent caller-supplied period before any calculation."""
    if period.start > period.end:
        raise KpiContractError(
            code="KPI_PERIOD_INVALID",
            message="Period start must not exceed period end.",
        )
    if period.end > period.cutoff.date():
        raise KpiContractError(
            code="KPI_CUTOFF_INCONSISTENT",
            message="Period end must not exceed the data cutoff date.",
        )


def _supplier_identity(
    inputs: KpiInputsSnapshot, supplier_id: str
) -> tuple[str | None, str | None]:
    for supplier in inputs.suppliers:
        if supplier.id == supplier_id:
            return supplier.origin_source_id, supplier.name
    return None, None


def _result(
    *,
    code: str,
    period: Period,
    value: Decimal | None,
    numerator: Decimal | None,
    denominator: Decimal | None,
    eligible_count: int = 0,
    excluded_unmeasurable_count: int = 0,
    unlinked_count: int = 0,
    warning_included_count: int = 0,
    evidence_ids: Sequence[str] = (),
    supplier_id: str | None = None,
    origin_source_id: str | None = None,
    supplier_name: str | None = None,
    currency: str | None = None,
) -> KpiResult:
    evidence, truncated = _evidence(evidence_ids)
    return KpiResult(
        kpi_code=code,
        kpi_catalog_version="1.0.0",
        period_start=period.start,
        period_end=period.end,
        data_cutoff_at=period.cutoff,
        supplier_id=supplier_id,
        origin_source_id=origin_source_id,
        supplier_name=supplier_name,
        currency=currency,
        value=value,
        numerator=numerator,
        denominator=denominator,
        eligible_count=eligible_count,
        excluded_unmeasurable_count=excluded_unmeasurable_count,
        unlinked_count=unlinked_count,
        warning_included_count=warning_included_count,
        evidence_entity_ids=evidence,
        evidence_truncated=truncated,
    )


def _classify_delivery(
    delivery: DeliveryRow,
    *,
    period: Period,
    po_by_id: dict[str, PurchaseOrderRow],
) -> tuple[str, PurchaseOrderRow | None]:
    """Classify a delivery as anchor_missing, out_of_period, unlinked, ineligible, ok."""
    if delivery.delivered_on is None:
        return "anchor_missing", None
    if not _in_period(delivery.delivered_on, period):
        return "out_of_period", None
    if delivery.purchase_order_id is None:
        return "unlinked", None
    purchase_order = po_by_id.get(delivery.purchase_order_id)
    if (
        purchase_order is None
        or delivery.reconciliation_status is not ReconciliationStatus.CONFIRMED
    ):
        return "unlinked", None
    if not is_eligible(delivery.validation_status):
        return "ineligible", None
    return "ok", purchase_order


# ----------------------------------------------------------------------
# Delivery family
# ----------------------------------------------------------------------
def _delivery_results(inputs: KpiInputsSnapshot, period: Period) -> list[KpiResult]:
    po_by_id: dict[str, PurchaseOrderRow] = {po.id: po for po in inputs.purchase_orders}
    results: list[KpiResult] = []

    # OTD_RATE: eligible on-time deliveries / eligible deliveries.
    numerator = 0
    denominator = 0
    excluded = 0
    unlinked = 0
    warnings = 0
    evidence: list[str] = []
    for delivery in inputs.deliveries:
        kind, po = _classify_delivery(delivery, period=period, po_by_id=po_by_id)
        if kind == "anchor_missing":
            excluded += 1
            continue
        if kind == "out_of_period":
            continue
        if kind == "unlinked":
            unlinked += 1
            continue
        if kind == "ineligible":
            excluded += 1
            continue
        assert po is not None
        on_time = is_on_time(
            delivery.delivered_on,
            po.committed_delivery_date,
            po.ordered_on,
        )
        if on_time is None:
            excluded += 1
            continue
        denominator += 1
        if on_time:
            numerator += 1
        if delivery.validation_status is ValidationStatus.WARNING:
            warnings += 1
        evidence.append(delivery.id)
    results.append(
        _result(
            code="OTD_RATE",
            period=period,
            value=_rate(Decimal(numerator), Decimal(denominator)),
            numerator=Decimal(numerator),
            denominator=Decimal(denominator),
            eligible_count=denominator,
            excluded_unmeasurable_count=excluded,
            unlinked_count=unlinked,
            warning_included_count=warnings,
            evidence_ids=evidence,
        )
    )

    # AVG_LEAD_TIME_DAYS: lead time for eligible deliveries.
    total_lead = 0
    lead_count = 0
    excluded = 0
    unlinked = 0
    warnings = 0
    evidence = []
    for delivery in inputs.deliveries:
        kind, po = _classify_delivery(delivery, period=period, po_by_id=po_by_id)
        if kind == "anchor_missing":
            excluded += 1
            continue
        if kind == "out_of_period":
            continue
        if kind == "unlinked":
            unlinked += 1
            continue
        if kind == "ineligible":
            excluded += 1
            continue
        assert po is not None
        lead = lead_time_days(delivery.delivered_on, po.ordered_on)
        if lead is None:
            excluded += 1
            continue
        total_lead += lead
        lead_count += 1
        if delivery.validation_status is ValidationStatus.WARNING:
            warnings += 1
        evidence.append(delivery.id)
    results.append(
        _result(
            code="AVG_LEAD_TIME_DAYS",
            period=period,
            value=_day_average(Decimal(total_lead), lead_count),
            numerator=Decimal(total_lead),
            denominator=Decimal(lead_count),
            eligible_count=lead_count,
            excluded_unmeasurable_count=excluded,
            unlinked_count=unlinked,
            warning_included_count=warnings,
            evidence_ids=evidence,
        )
    )

    # AVG_DELIVERY_DELAY_DAYS and LATE_DELIVERY_COUNT: late deliveries only.
    total_delay = 0
    late_count = 0
    excluded = 0
    unlinked = 0
    warnings = 0
    evidence = []
    for delivery in inputs.deliveries:
        kind, po = _classify_delivery(delivery, period=period, po_by_id=po_by_id)
        if kind == "anchor_missing":
            excluded += 1
            continue
        if kind == "out_of_period":
            continue
        if kind == "unlinked":
            unlinked += 1
            continue
        if kind == "ineligible":
            excluded += 1
            continue
        assert po is not None
        on_time = is_on_time(
            delivery.delivered_on,
            po.committed_delivery_date,
            po.ordered_on,
        )
        if on_time is None:
            excluded += 1
            continue
        if po.committed_delivery_date is None or delivery.delivered_on is None:
            excluded += 1
            continue
        if delivery.delivered_on <= po.committed_delivery_date:
            continue
        delay = delay_days(delivery.delivered_on, po.committed_delivery_date, po.ordered_on)
        if delay is None:
            excluded += 1
            continue
        total_delay += delay
        late_count += 1
        if delivery.validation_status is ValidationStatus.WARNING:
            warnings += 1
        evidence.append(delivery.id)

    results.append(
        _result(
            code="AVG_DELIVERY_DELAY_DAYS",
            period=period,
            value=_day_average(Decimal(total_delay), late_count),
            numerator=Decimal(total_delay),
            denominator=Decimal(late_count),
            eligible_count=late_count,
            excluded_unmeasurable_count=excluded,
            unlinked_count=unlinked,
            warning_included_count=warnings,
            evidence_ids=evidence,
        )
    )
    results.append(
        _result(
            code="LATE_DELIVERY_COUNT",
            period=period,
            value=Decimal(late_count),
            numerator=Decimal(late_count),
            denominator=None,
            eligible_count=late_count,
            excluded_unmeasurable_count=excluded,
            unlinked_count=unlinked,
            warning_included_count=warnings,
            evidence_ids=evidence,
        )
    )
    return results


# ----------------------------------------------------------------------
# Tracking family
# ----------------------------------------------------------------------
def _has_confirmed_po(requisition_id: str, inputs: KpiInputsSnapshot) -> bool:
    return any(
        po.requisition_id == requisition_id
        and po.reconciliation_status is ReconciliationStatus.CONFIRMED
        for po in inputs.purchase_orders
    )


def _has_confirmed_delivery(purchase_order_id: str, inputs: KpiInputsSnapshot) -> bool:
    return any(
        delivery.purchase_order_id == purchase_order_id
        and delivery.reconciliation_status is ReconciliationStatus.CONFIRMED
        for delivery in inputs.deliveries
    )


def _tracking_results(inputs: KpiInputsSnapshot, period: Period) -> list[KpiResult]:
    cutoff_date = period.cutoff.date()
    results: list[KpiResult] = []

    count = 0
    excluded = 0
    warnings = 0
    evidence: list[str] = []
    for requisition in inputs.requisitions:
        if requisition.status != "OPEN":
            continue
        if requisition.requested_on is None:
            excluded += 1
            continue
        if not _in_period(requisition.requested_on, period):
            continue
        if not is_eligible(requisition.validation_status):
            excluded += 1
            continue
        count += 1
        if requisition.validation_status is ValidationStatus.WARNING:
            warnings += 1
        evidence.append(requisition.id)
    results.append(
        _result(
            code="OPEN_REQUISITION_COUNT",
            period=period,
            value=Decimal(count),
            numerator=Decimal(count),
            denominator=None,
            eligible_count=count,
            excluded_unmeasurable_count=excluded,
            warning_included_count=warnings,
            evidence_ids=evidence,
        )
    )

    count = 0
    excluded = 0
    warnings = 0
    evidence = []
    for requisition in inputs.requisitions:
        if requisition.status is not None:
            continue
        if requisition.requested_on is None:
            excluded += 1
            continue
        if not _in_period(requisition.requested_on, period):
            continue
        if not is_eligible(requisition.validation_status):
            excluded += 1
            continue
        if _has_confirmed_po(requisition.id, inputs):
            continue
        count += 1
        if requisition.validation_status is ValidationStatus.WARNING:
            warnings += 1
        evidence.append(requisition.id)
    results.append(
        _result(
            code="OPEN_REQUISITION_UNKNOWN_COUNT",
            period=period,
            value=Decimal(count),
            numerator=Decimal(count),
            denominator=None,
            eligible_count=count,
            excluded_unmeasurable_count=excluded,
            warning_included_count=warnings,
            evidence_ids=evidence,
        )
    )

    count = 0
    excluded = 0
    warnings = 0
    evidence = []
    for po in inputs.purchase_orders:
        if not is_pending(po.status):
            continue
        if po.ordered_on is None:
            excluded += 1
            continue
        if not _in_period(po.ordered_on, period):
            continue
        if not is_eligible(po.validation_status):
            excluded += 1
            continue
        count += 1
        if po.validation_status is ValidationStatus.WARNING:
            warnings += 1
        evidence.append(po.id)
    results.append(
        _result(
            code="PENDING_PO_COUNT",
            period=period,
            value=Decimal(count),
            numerator=Decimal(count),
            denominator=None,
            eligible_count=count,
            excluded_unmeasurable_count=excluded,
            warning_included_count=warnings,
            evidence_ids=evidence,
        )
    )

    count = 0
    excluded = 0
    warnings = 0
    evidence = []
    for po in inputs.purchase_orders:
        if po.status is not None:
            continue
        if po.ordered_on is None:
            excluded += 1
            continue
        if not _in_period(po.ordered_on, period):
            continue
        if not is_eligible(po.validation_status):
            excluded += 1
            continue
        if _has_confirmed_delivery(po.id, inputs):
            continue
        count += 1
        if po.validation_status is ValidationStatus.WARNING:
            warnings += 1
        evidence.append(po.id)
    results.append(
        _result(
            code="PENDING_PO_UNKNOWN_COUNT",
            period=period,
            value=Decimal(count),
            numerator=Decimal(count),
            denominator=None,
            eligible_count=count,
            excluded_unmeasurable_count=excluded,
            warning_included_count=warnings,
            evidence_ids=evidence,
        )
    )

    count = 0
    excluded = 0
    warnings = 0
    evidence = []
    for po in inputs.purchase_orders:
        if not is_pending(po.status):
            continue
        if po.ordered_on is None:
            excluded += 1
            continue
        if not _in_period(po.ordered_on, period):
            continue
        if not is_eligible(po.validation_status):
            excluded += 1
            continue
        if not is_overdue(po.status, po.committed_delivery_date, cutoff_date):
            continue
        count += 1
        if po.validation_status is ValidationStatus.WARNING:
            warnings += 1
        evidence.append(po.id)
    results.append(
        _result(
            code="OVERDUE_PO_COUNT",
            period=period,
            value=Decimal(count),
            numerator=Decimal(count),
            denominator=None,
            eligible_count=count,
            excluded_unmeasurable_count=excluded,
            warning_included_count=warnings,
            evidence_ids=evidence,
        )
    )
    return results


# ----------------------------------------------------------------------
# Supplier family
# ----------------------------------------------------------------------
@dataclass
class _QuoteResponseAccumulator:
    total: int = 0
    count: int = 0
    excluded: int = 0
    unlinked: int = 0
    warning: int = 0
    evidence: list[str] = field(default_factory=list)


@dataclass
class _SpendAccumulator:
    total: Decimal = field(default_factory=lambda: Decimal(0))
    count: int = 0
    excluded: int = 0
    warning: int = 0
    evidence: list[str] = field(default_factory=list)


@dataclass
class _VarianceAccumulator:
    numerator: Decimal = field(default_factory=lambda: Decimal(0))
    denominator: Decimal = field(default_factory=lambda: Decimal(0))
    count: int = 0
    excluded: int = 0
    unlinked: int = 0
    warning: int = 0
    evidence: list[str] = field(default_factory=list)


def _supplier_results(inputs: KpiInputsSnapshot, period: Period) -> list[KpiResult]:
    results: list[KpiResult] = []
    results.extend(_average_quote_response(inputs, period))
    results.extend(_po_spend(inputs, period))
    results.extend(_quote_to_po_variance(inputs, period))
    return results


def _average_quote_response(inputs: KpiInputsSnapshot, period: Period) -> list[KpiResult]:
    requisitions = {req.id: req for req in inputs.requisitions}
    grouped: dict[str, _QuoteResponseAccumulator] = {}

    for quote in inputs.quotes:
        if quote.supplier_id is None:
            continue
        item = grouped.setdefault(quote.supplier_id, _QuoteResponseAccumulator())
        if quote.quoted_on is None:
            item.excluded += 1
            continue
        if not _in_period(quote.quoted_on, period):
            continue
        if (
            quote.requisition_id is None
            or quote.reconciliation_status is not ReconciliationStatus.CONFIRMED
        ):
            item.unlinked += 1
            continue
        requisition = requisitions.get(quote.requisition_id)
        if requisition is None:
            item.unlinked += 1
            continue
        if not is_eligible(quote.validation_status):
            item.excluded += 1
            continue
        response = quote_response_days(quote.quoted_on, requisition.requested_on)
        if response is None:
            item.excluded += 1
            continue
        item.total += response
        item.count += 1
        if quote.validation_status is ValidationStatus.WARNING:
            item.warning += 1
        item.evidence.append(quote.id)

    results: list[KpiResult] = []
    for supplier_id in sorted(grouped):
        item = grouped[supplier_id]
        if item.excluded == 0 and item.count == 0 and item.unlinked == 0:
            continue
        origin, name = _supplier_identity(inputs, supplier_id)
        results.append(
            _result(
                code="AVG_QUOTE_RESPONSE_DAYS",
                period=period,
                value=_day_average(Decimal(item.total), item.count),
                numerator=Decimal(item.total),
                denominator=Decimal(item.count),
                eligible_count=item.count,
                excluded_unmeasurable_count=item.excluded,
                unlinked_count=item.unlinked,
                warning_included_count=item.warning,
                evidence_ids=item.evidence,
                supplier_id=supplier_id,
                origin_source_id=origin,
                supplier_name=name,
            )
        )
    return results


def _po_spend(inputs: KpiInputsSnapshot, period: Period) -> list[KpiResult]:
    grouped: dict[tuple[str, str | None], _SpendAccumulator] = {}

    for po in inputs.purchase_orders:
        if po.status == "CANCELLED":
            continue
        if po.supplier_id is None:
            continue
        currency = po.currency if _valid_currency(po.currency) else None
        item = grouped.setdefault((po.supplier_id, currency), _SpendAccumulator())
        if po.ordered_on is None:
            item.excluded += 1
            continue
        if not _in_period(po.ordered_on, period):
            continue
        if not is_eligible(po.validation_status):
            item.excluded += 1
            continue
        if po.total_amount is None or currency is None:
            item.excluded += 1
            continue
        item.total += po.total_amount
        item.count += 1
        if po.validation_status is ValidationStatus.WARNING:
            item.warning += 1
        item.evidence.append(po.id)

    results: list[KpiResult] = []
    for key in sorted(grouped, key=lambda value: (value[0], value[1] or "")):
        supplier_id, currency = key
        item = grouped[key]
        if item.excluded == 0 and item.count == 0:
            continue
        origin, name = _supplier_identity(inputs, supplier_id)
        total = _money_sum(item.total) if item.count else None
        results.append(
            _result(
                code="PO_SPEND_BY_CURRENCY",
                period=period,
                value=total,
                numerator=total,
                denominator=None,
                eligible_count=item.count,
                excluded_unmeasurable_count=item.excluded,
                warning_included_count=item.warning,
                evidence_ids=item.evidence,
                supplier_id=supplier_id,
                origin_source_id=origin,
                supplier_name=name,
                currency=currency,
            )
        )
    return results


def _quote_to_po_variance(inputs: KpiInputsSnapshot, period: Period) -> list[KpiResult]:
    requisitions = {req.id: req for req in inputs.requisitions}
    # Index quotes by their link key once per evaluation. Both sides of the
    # match share these curated fields, so the index is an exact partition of
    # the predicate scan below and changes no result or ordering.
    quotes_by_link: dict[tuple[str | None, str | None, str | None], list[QuoteRow]] = {}
    for quote in inputs.quotes:
        quotes_by_link.setdefault(
            (quote.requisition_id, quote.supplier_id, quote.currency), []
        ).append(quote)
    grouped: dict[tuple[str, str | None], _VarianceAccumulator] = {}

    for po in inputs.purchase_orders:
        if po.status == "CANCELLED":
            continue
        if po.supplier_id is None:
            continue
        currency = po.currency if _valid_currency(po.currency) else None
        item = grouped.setdefault((po.supplier_id, currency), _VarianceAccumulator())
        if po.ordered_on is None:
            item.excluded += 1
            continue
        if not _in_period(po.ordered_on, period):
            continue
        if not is_eligible(po.validation_status):
            item.excluded += 1
            continue
        if po.total_amount is None or currency is None:
            item.excluded += 1
            continue
        if (
            po.requisition_id is None
            or po.reconciliation_status is not ReconciliationStatus.CONFIRMED
        ):
            item.unlinked += 1
            continue
        requisition = requisitions.get(po.requisition_id)
        if requisition is None:
            item.unlinked += 1
            continue
        matches = [
            quote
            for quote in quotes_by_link.get((po.requisition_id, po.supplier_id, po.currency), ())
            if quote.amount is not None
            and quote.reconciliation_status is ReconciliationStatus.CONFIRMED
            and is_eligible(quote.validation_status)
        ]
        if len(matches) != 1:
            item.excluded += 1
            continue
        quote = matches[0]
        assert quote.amount is not None
        item.numerator += po.total_amount - quote.amount
        item.denominator += quote.amount
        item.count += 1
        if (
            po.validation_status is ValidationStatus.WARNING
            or quote.validation_status is ValidationStatus.WARNING
        ):
            item.warning += 1
        item.evidence.extend([po.id, quote.id])

    results: list[KpiResult] = []
    for key in sorted(grouped, key=lambda value: (value[0], value[1] or "")):
        supplier_id, currency = key
        item = grouped[key]
        if item.excluded == 0 and item.unlinked == 0 and item.count == 0:
            continue
        origin, name = _supplier_identity(inputs, supplier_id)
        results.append(
            _result(
                code="QUOTE_TO_PO_PRICE_VARIANCE",
                period=period,
                value=_rate(item.numerator, item.denominator),
                numerator=item.numerator,
                denominator=item.denominator,
                eligible_count=item.count,
                excluded_unmeasurable_count=item.excluded,
                unlinked_count=item.unlinked,
                warning_included_count=item.warning,
                evidence_ids=item.evidence,
                supplier_id=supplier_id,
                origin_source_id=origin,
                supplier_name=name,
                currency=currency,
            )
        )
    return results


# ----------------------------------------------------------------------
# SLA results and coverage
# ----------------------------------------------------------------------
def _sla_results(
    cases: Sequence[SlaEvaluation], period: Period
) -> tuple[list[KpiResult], SlaCoverage]:
    compliant = [case for case in cases if case.status == "COMPLIANT"]
    breach = [case for case in cases if case.status == "BREACH"]
    unmeasurable = [case for case in cases if case.status == "UNMEASURABLE"]
    not_applicable = [case for case in cases if case.status == "NOT_APPLICABLE"]
    applicable = len(compliant) + len(breach)

    coverage = SlaCoverage(
        applicable_case_count=applicable,
        compliant_case_count=len(compliant),
        breach_case_count=len(breach),
        unmeasurable_case_count=len(unmeasurable),
        not_applicable_case_count=len(not_applicable),
    )

    applicable_cases = [*compliant, *breach]
    applicable_evidence = [
        entity_id for case in applicable_cases for entity_id in case.evidence_entity_ids
    ]
    results = [
        _result(
            code="SLA_COMPLIANCE_RATE",
            period=period,
            value=_rate(Decimal(len(compliant)), Decimal(applicable)),
            numerator=Decimal(len(compliant)),
            denominator=Decimal(applicable),
            eligible_count=applicable,
            excluded_unmeasurable_count=len(unmeasurable),
            warning_included_count=sum(case.warning_count for case in applicable_cases),
            evidence_ids=applicable_evidence,
        )
    ]

    breach_evidence = [entity_id for case in breach for entity_id in case.evidence_entity_ids]
    results.append(
        _result(
            code="SLA_BREACH_COUNT",
            period=period,
            value=Decimal(len(breach)),
            numerator=Decimal(len(breach)),
            denominator=None,
            eligible_count=len(breach),
            excluded_unmeasurable_count=len(unmeasurable),
            warning_included_count=sum(case.warning_count for case in breach),
            evidence_ids=breach_evidence,
        )
    )
    return results, coverage


# ----------------------------------------------------------------------
# Data quality composite
# ----------------------------------------------------------------------
def data_quality_summary(quality: QualitySnapshot | None) -> DataQualitySummary | None:
    """Return the four grouped component counts, or None when no snapshot is supplied."""
    if quality is None:
        return None
    return DataQualitySummary(
        quarantined_by_entity=dict(quality.quarantined_by_entity),
        warning_by_entity=dict(quality.warning_by_entity),
        unresolved_by_entity=dict(quality.unresolved_by_entity),
        ambiguous_by_entity=dict(quality.ambiguous_by_entity),
    )


# ----------------------------------------------------------------------
# Operational risk summary
# ----------------------------------------------------------------------
def _risk_summary(
    results: Sequence[KpiResult],
    cases: Sequence[SlaEvaluation],
    quality: DataQualitySummary | None,
    period: Period,
) -> OperationalRiskSummary:
    def count(code: str) -> int:
        for result in results:
            if result.kpi_code == code and result.supplier_id is None and result.currency is None:
                return int(result.value or 0)
        return 0

    def evidence(code: str) -> list[str]:
        for result in results:
            if result.kpi_code == code and result.supplier_id is None and result.currency is None:
                return list(result.evidence_entity_ids)
        return []

    breach_cases = [case for case in cases if case.status == "BREACH"]
    breach_evidence = sorted(
        {entity_id for case in breach_cases for entity_id in case.evidence_entity_ids}
    )

    return assemble_risk_summary(
        period_start=period.start,
        period_end=period.end,
        cutoff=period.cutoff,
        late_delivery_count=count("LATE_DELIVERY_COUNT"),
        overdue_po_count=count("OVERDUE_PO_COUNT"),
        sla_breach_count=count("SLA_BREACH_COUNT"),
        quarantined_source_record_count=(quality.quarantined_source_record_count if quality else 0),
        warning_curated_row_count=quality.warning_curated_row_count if quality else 0,
        unresolved_link_count=quality.unresolved_link_count if quality else 0,
        ambiguous_link_count=quality.ambiguous_link_count if quality else 0,
        late_delivery_evidence=evidence("LATE_DELIVERY_COUNT"),
        overdue_po_evidence=evidence("OVERDUE_PO_COUNT"),
        sla_breach_evidence=breach_evidence,
    )


# ----------------------------------------------------------------------
# Composition
# ----------------------------------------------------------------------
def evaluate_bundle(
    inputs: KpiInputsSnapshot,
    *,
    period: Period,
    sla_catalog: SlaCatalog,
    quality: QualitySnapshot | None = None,
) -> KpiBundle:
    """Return a frozen KpiBundle for one period and snapshot."""
    _validate_period(period)
    results: list[KpiResult] = []
    results.extend(_delivery_results(inputs, period))
    results.extend(_tracking_results(inputs, period))
    results.extend(_supplier_results(inputs, period))

    cases = evaluate_sla_cases(inputs, period=period, catalog=sla_catalog)
    sla_results, coverage = _sla_results(cases, period)
    results.extend(sla_results)

    data_quality = data_quality_summary(quality)
    risk = _risk_summary(results, cases, data_quality, period)

    return KpiBundle(
        period_start=period.start,
        period_end=period.end,
        cutoff=period.cutoff,
        results=tuple(results),
        sla_evaluations=tuple(cases),
        sla_coverage=coverage,
        data_quality=data_quality,
        risk_summary=risk,
    )


class KPICalculator:
    """Composition engine: pure functions over typed inputs and the SDD 001 catalog."""

    def evaluate(
        self,
        inputs: KpiInputsSnapshot,
        *,
        period: Period,
        sla_catalog: SlaCatalog,
        quality: QualitySnapshot | None = None,
    ) -> KpiBundle:
        return evaluate_bundle(
            inputs,
            period=period,
            sla_catalog=sla_catalog,
            quality=quality,
        )
