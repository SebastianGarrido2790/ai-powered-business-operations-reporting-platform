"""Pure row-builder tests for analytics read models (SDD 003)."""

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.modules.sourcing.analytics.inputs import DocumentNumbers, QuarantinedRecord
from app.modules.sourcing.analytics.rows import build_snapshot_rows
from app.modules.sourcing.config.slas import (
    SlaCatalog,
    SlaMetric,
    SlaRule,
    SupplierSlaScope,
    compute_catalog_identity,
)
from app.modules.sourcing.kpi import (
    DeliveryRow,
    KpiBundle,
    KpiContractError,
    KpiInputsSnapshot,
    Period,
    PurchaseOrderRow,
    QualitySnapshot,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
    evaluate,
)
from app.modules.sourcing.kpi.types import ReconciliationStatus, ValidationStatus

SUPPLIER_ID = "11111111-1111-1111-1111-111111111111"
REQUISITION_ID = "22222222-2222-2222-2222-222222222222"
QUOTE_ID = "33333333-3333-3333-3333-333333333333"
PO_ID = "44444444-4444-4444-4444-444444444444"
DELIVERY_ON_TIME_ID = "55555555-5555-5555-5555-555555555555"
DELIVERY_LATE_ID = "66666666-6666-6666-6666-666666666666"
DELIVERY_DECEMBER_ID = "77777777-7777-7777-7777-777777777777"
PO_DECEMBER_ID = "88888888-8888-8888-8888-888888888888"

CUTOFF = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
PERIOD = Period(start=date(2026, 11, 1), end=date(2026, 11, 29), cutoff=CUTOFF)
MONTH_END = date(2026, 11, 30)
RUN_ID = uuid.UUID("77777777-7777-7777-7777-777777777777")


def _supplier() -> SupplierRow:
    return SupplierRow(
        id=SUPPLIER_ID,
        origin_source_id="supplier_feed",
        origin_external_record_id="ext-1",
        name="Acme",
        country="US",
        category="IT",
        validation_status=ValidationStatus.VALID,
        reconciliation_status=ReconciliationStatus.CONFIRMED,
    )


def _snapshot() -> KpiInputsSnapshot:
    return KpiInputsSnapshot(
        suppliers=[_supplier()],
        requisitions=[
            RequisitionRow(
                id=REQUISITION_ID,
                supplier_id=SUPPLIER_ID,
                requested_on=date(2026, 11, 2),
                status="OPEN",
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        ],
        quotes=[
            QuoteRow(
                id=QUOTE_ID,
                supplier_id=SUPPLIER_ID,
                requisition_id=REQUISITION_ID,
                quoted_on=date(2026, 11, 4),
                lead_time_days=5,
                amount=Decimal("100.5000"),
                currency="USD",
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        ],
        purchase_orders=[
            PurchaseOrderRow(
                id=PO_ID,
                supplier_id=SUPPLIER_ID,
                requisition_id=REQUISITION_ID,
                ordered_on=date(2026, 11, 5),
                committed_delivery_date=date(2026, 11, 15),
                status="OPEN",
                total_amount=Decimal("120.2500"),
                currency="USD",
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        ],
        deliveries=[
            DeliveryRow(
                id=DELIVERY_ON_TIME_ID,
                purchase_order_id=PO_ID,
                delivered_on=date(2026, 11, 10),
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            ),
            DeliveryRow(
                id=DELIVERY_LATE_ID,
                purchase_order_id=PO_ID,
                delivered_on=date(2026, 11, 20),
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            ),
        ],
    )


def _numbers() -> DocumentNumbers:
    return DocumentNumbers(
        requisitions={REQUISITION_ID: "REQ-1"},
        quotes={QUOTE_ID: "QUO-1"},
        purchase_orders={PO_ID: "PO-1"},
        deliveries={DELIVERY_ON_TIME_ID: "DLV-1", DELIVERY_LATE_ID: "DLV-2"},
        needed_by={REQUISITION_ID: date(2026, 11, 20)},
        origin_source_ids={
            ("supplier", SUPPLIER_ID): "supplier_feed",
            ("requisition", REQUISITION_ID): "supplier_feed",
            ("quote", QUOTE_ID): "supplier_feed",
            ("purchase_order", PO_ID): "supplier_feed",
            ("delivery", DELIVERY_ON_TIME_ID): "supplier_feed",
            ("delivery", DELIVERY_LATE_ID): "supplier_feed",
        },
    )


def _catalog() -> SlaCatalog:
    rules = (
        SlaRule(
            sla_id="SLA-OTD-1",
            scope=SupplierSlaScope(
                type="supplier",
                origin_source_id="supplier_feed",
                supplier_external_id="ext-1",
            ),
            metric=SlaMetric.OTD_RATE,
            target="0.9",  # type: ignore[arg-type]
            effective_from=date(2026, 1, 1),
            owner="Procurement",
        ),
        SlaRule(
            sla_id="SLA-LEAD-1",
            scope={"type": "category", "category": "IT"},  # type: ignore[arg-type]
            metric=SlaMetric.MAX_LEAD_TIME_DAYS,
            target="10",  # type: ignore[arg-type]
            effective_from=date(2026, 1, 1),
            owner="Procurement",
        ),
    )
    digest, resolved = compute_catalog_identity("1.0.0", rules)
    return SlaCatalog(
        version=1,
        catalog_version="1.0.0",
        rules=rules,
        catalog_hash=digest,
        resolved_version=resolved,
    )


def _bundles() -> tuple[list[KpiBundle], KpiBundle]:
    snapshot = _snapshot()
    catalog = _catalog()
    quality = QualitySnapshot(
        quarantined_by_entity={},
        warning_by_entity={},
        unresolved_by_entity={},
        ambiguous_by_entity={},
    )
    monthly = replace(
        evaluate(snapshot, period=PERIOD, sla_catalog=catalog, quality=quality),
        period_end=MONTH_END,
    )
    cumulative = evaluate(
        snapshot,
        period=Period(start=date(2026, 11, 1), end=date(2026, 11, 29), cutoff=CUTOFF),
        sla_catalog=catalog,
        quality=quality,
    )
    return [monthly], cumulative


def _build(
    *,
    snapshot: KpiInputsSnapshot | None = None,
    monthly: list[KpiBundle] | None = None,
    cumulative: KpiBundle | None = None,
) -> dict[str, list[dict[str, object]]]:
    default_monthly, default_cumulative = _bundles()
    return build_snapshot_rows(
        snapshot=snapshot or _snapshot(),
        numbers=_numbers(),
        quarantined_records=(
            QuarantinedRecord(
                id="aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
                entity_type="supplier",
                received_at=datetime(2026, 11, 12, 9, tzinfo=UTC),
            ),
        ),
        catalog=_catalog(),
        refresh_run_id=RUN_ID,
        cutoff=CUTOFF,
        monthly=default_monthly if monthly is None else monthly,
        cumulative=default_cumulative if cumulative is None else cumulative,
    )


def test_dimension_resolves_sla_coverage_at_the_cutoff() -> None:
    rows = _build()["dim_suppliers"]

    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == uuid.UUID(SUPPLIER_ID)
    assert row["refresh_run_id"] == RUN_ID
    assert row["data_cutoff_at"] == CUTOFF
    assert row["sla_coverage"] == ["MAX_LEAD_TIME_DAYS", "OTD_RATE"]
    assert row["validation_status"] == "VALID"
    assert row["reconciliation_status"] == "CONFIRMED"


def test_quarantined_source_records_are_snapshotted_with_lineage() -> None:
    rows = _build()["fact_quarantined_records"]

    assert rows == [
        {
            "source_record_id": uuid.UUID("aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"),
            "refresh_run_id": RUN_ID,
            "data_cutoff_at": CUTOFF,
            "entity_type": "supplier",
            "received_at": datetime(2026, 11, 12, 9, tzinfo=UTC),
        }
    ]


def test_facts_copy_every_derived_field_and_document_number() -> None:
    rows = _build()

    requisition = rows["fact_requisitions"][0]
    assert requisition["requisition_number"] == "REQ-1"
    assert requisition["period_month"] == date(2026, 11, 1)

    quote = rows["fact_quotes"][0]
    assert quote["quoted_lead_time_days"] == 5
    assert quote["quote_response_days"] == 2
    assert quote["amount"] == Decimal("100.5000")

    purchase_order = rows["fact_purchase_orders"][0]
    assert purchase_order["is_pending"] is True
    assert purchase_order["is_overdue"] is True

    deliveries = {row["id"]: row for row in rows["fact_deliveries"]}
    on_time = deliveries[uuid.UUID(DELIVERY_ON_TIME_ID)]
    late = deliveries[uuid.UUID(DELIVERY_LATE_ID)]
    assert (on_time["is_on_time"], on_time["lead_time_days"], on_time["delay_days"]) == (
        True,
        5,
        0,
    )
    assert (late["is_on_time"], late["lead_time_days"], late["delay_days"]) == (False, 15, 5)
    assert on_time["sla_status"] == "BREACH"
    assert late["sla_status"] == "BREACH"


def test_kpi_aggregates_are_one_to_one_with_sdd_002_results() -> None:
    monthly, cumulative = _bundles()
    rows = _build(monthly=monthly, cumulative=cumulative)
    kpi_rows = rows["agg_operational_kpis"]

    assert len(kpi_rows) == len(monthly[0].results) + len(cumulative.results)
    assert {row["period_kind"] for row in kpi_rows} == {"MONTH", "CUMULATIVE"}
    assert all(row["refresh_run_id"] == RUN_ID for row in kpi_rows)
    assert all(row["data_cutoff_at"] == CUTOFF for row in kpi_rows)

    otd = next(result for result in monthly[0].results if result.kpi_code == "OTD_RATE")
    stored = next(
        row for row in kpi_rows if row["period_kind"] == "MONTH" and row["kpi_code"] == "OTD_RATE"
    )
    assert stored["value"] == otd.value
    assert stored["numerator"] == otd.numerator
    assert stored["denominator"] == otd.denominator
    assert stored["evidence_entity_ids"] == [uuid.UUID(str(i)) for i in otd.evidence_entity_ids]


def test_supplier_performance_rolls_up_stored_and_sdd_002_values() -> None:
    rows = _build()["agg_supplier_performance"]

    assert len(rows) == 2
    monthly = next(row for row in rows if row["period_kind"] == "MONTH")
    assert monthly["supplier_id"] == uuid.UUID(SUPPLIER_ID)
    assert monthly["otd_rate"] == Decimal("0.5000")
    assert monthly["average_lead_time_days"] == Decimal("10.0000")
    assert monthly["average_delay_days"] == Decimal("5.0000")
    assert monthly["average_quote_response_days"] == Decimal("2.0000")
    assert monthly["spend_by_currency"] == {"USD": "120.2500"}
    assert monthly["sla_applicable_case_count"] == 2
    assert monthly["sla_compliant_case_count"] == 1
    assert monthly["sla_breach_case_count"] == 1
    assert monthly["sla_not_applicable_case_count"] == 1


def test_supplier_delivery_rollups_are_scoped_to_each_month() -> None:
    base = _snapshot()
    december_po = PurchaseOrderRow(
        id=PO_DECEMBER_ID,
        supplier_id=SUPPLIER_ID,
        requisition_id=REQUISITION_ID,
        ordered_on=date(2026, 12, 1),
        committed_delivery_date=date(2026, 12, 5),
        status="CLOSED",
        total_amount=Decimal("50.0000"),
        currency="USD",
        validation_status=ValidationStatus.VALID,
        reconciliation_status=ReconciliationStatus.CONFIRMED,
    )
    december_delivery = DeliveryRow(
        id=DELIVERY_DECEMBER_ID,
        purchase_order_id=PO_DECEMBER_ID,
        delivered_on=date(2026, 12, 10),
        validation_status=ValidationStatus.VALID,
        reconciliation_status=ReconciliationStatus.CONFIRMED,
    )
    snapshot = replace(
        base,
        purchase_orders=[*base.purchase_orders, december_po],
        deliveries=[*base.deliveries, december_delivery],
    )
    catalog = _catalog()
    cutoff = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
    quality = QualitySnapshot({}, {}, {}, {})
    november = evaluate(
        snapshot,
        period=Period(date(2026, 11, 1), date(2026, 11, 30), cutoff),
        sla_catalog=catalog,
        quality=quality,
    )
    december = evaluate(
        snapshot,
        period=Period(date(2026, 12, 1), date(2026, 12, 31), cutoff),
        sla_catalog=catalog,
        quality=quality,
    )
    cumulative = evaluate(
        snapshot,
        period=Period(date(2026, 11, 1), date(2026, 12, 31), cutoff),
        sla_catalog=catalog,
        quality=quality,
    )
    numbers = _numbers()
    numbers = replace(
        numbers,
        purchase_orders={**numbers.purchase_orders, PO_DECEMBER_ID: "PO-DEC"},
        deliveries={**numbers.deliveries, DELIVERY_DECEMBER_ID: "DLV-DEC"},
        origin_source_ids={
            **numbers.origin_source_ids,
            ("purchase_order", PO_DECEMBER_ID): "supplier_feed",
            ("delivery", DELIVERY_DECEMBER_ID): "supplier_feed",
        },
    )
    rows = build_snapshot_rows(
        snapshot=snapshot,
        numbers=numbers,
        quarantined_records=(),
        catalog=catalog,
        refresh_run_id=RUN_ID,
        cutoff=cutoff,
        monthly=[november, december],
        cumulative=cumulative,
    )["agg_supplier_performance"]
    monthly_rows = {row["period_start"]: row for row in rows if row["period_kind"] == "MONTH"}

    assert monthly_rows[date(2026, 11, 1)]["otd_rate"] == Decimal("0.5000")
    assert monthly_rows[date(2026, 11, 1)]["average_lead_time_days"] == Decimal("10.0000")
    assert monthly_rows[date(2026, 12, 1)]["otd_rate"] == Decimal("0.0000")
    assert monthly_rows[date(2026, 12, 1)]["average_lead_time_days"] == Decimal("9.0000")
    assert monthly_rows[date(2026, 12, 1)]["average_delay_days"] == Decimal("5.0000")


def test_sla_aggregate_maps_rule_scope_and_counts() -> None:
    rows = _build()["agg_sla_compliance"]
    by_metric = {row["metric"]: row for row in rows if row["period_kind"] == "MONTH"}

    otd = by_metric["OTD_RATE"]
    assert otd["sla_id"] == "SLA-OTD-1"
    assert otd["rule_scope_type"] == "supplier"
    assert otd["sla_status"] == "BREACH"
    assert otd["target"] == Decimal("0.9")

    lead = by_metric["MAX_LEAD_TIME_DAYS"]
    assert lead["rule_scope_type"] == "category"
    assert lead["sla_status"] == "COMPLIANT"

    not_applicable = by_metric["MAX_QUOTE_RESPONSE_DAYS"]
    assert not_applicable["sla_status"] == "NOT_APPLICABLE"
    assert not_applicable["not_applicable_count"] == 1
    assert not_applicable["sla_id"] is None


def test_risk_aggregate_persists_the_cumulative_summary() -> None:
    _, cumulative = _bundles()
    rows = _build(cumulative=cumulative)["agg_operational_risks"]

    assert len(rows) == 1
    row = rows[0]
    summary = cumulative.risk_summary
    assert summary is not None
    assert row["period_kind"] == "CUMULATIVE"
    assert row["late_delivery_count"] == summary.late_delivery_count
    assert row["sla_breach_count"] == summary.sla_breach_count
    assert row["late_delivery_evidence_truncated"] is False


def test_evidence_and_truncation_flags_are_copied_not_recomputed() -> None:
    monthly, cumulative = _bundles()
    original = next(result for result in monthly[0].results if result.kpi_code == "OTD_RATE")
    truncated = replace(
        original,
        evidence_entity_ids=tuple([DELIVERY_ON_TIME_ID] * 201),
        evidence_truncated=True,
    )
    bundle = replace(monthly[0], results=(truncated,))

    rows = _build(monthly=[bundle], cumulative=cumulative)["agg_operational_kpis"]
    stored = next(
        row for row in rows if row["period_kind"] == "MONTH" and row["kpi_code"] == "OTD_RATE"
    )

    assert stored["evidence_truncated"] is True
    assert len(stored["evidence_entity_ids"]) == 201  # type: ignore[arg-type]


def test_rows_are_identical_regardless_of_input_order() -> None:
    snapshot = _snapshot()
    reversed_snapshot = KpiInputsSnapshot(
        suppliers=list(reversed(snapshot.suppliers)),
        requisitions=list(reversed(snapshot.requisitions)),
        quotes=list(reversed(snapshot.quotes)),
        purchase_orders=list(reversed(snapshot.purchase_orders)),
        deliveries=list(reversed(snapshot.deliveries)),
    )
    monthly, cumulative = _bundles()

    assert _build(snapshot=snapshot, monthly=monthly, cumulative=cumulative) == _build(
        snapshot=reversed_snapshot, monthly=monthly, cumulative=cumulative
    )


def test_invalid_evidence_identifier_is_a_contract_error() -> None:
    monthly, cumulative = _bundles()
    original = next(result for result in monthly[0].results if result.kpi_code == "OTD_RATE")
    broken = replace(original, evidence_entity_ids=("not-a-uuid",))
    bundle = replace(monthly[0], results=(broken,))

    with pytest.raises(KpiContractError, match="not a UUID"):
        _build(monthly=[bundle], cumulative=cumulative)
