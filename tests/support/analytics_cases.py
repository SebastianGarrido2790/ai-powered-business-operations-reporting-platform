"""Reusable builders for SDD 003 analytics refresh tests."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine

from app.core.persistence.job_store import JobClaim
from app.modules.sourcing.analytics import (
    AnalyticsRefreshHandler,
    CuratedInputs,
    DocumentNumbers,
    PostgresAnalyticsStore,
)
from app.modules.sourcing.analytics.inputs import QuarantinedRecord
from app.modules.sourcing.config.slas import SlaCatalog
from app.modules.sourcing.kpi import (
    DeliveryRow,
    KpiInputsSnapshot,
    PurchaseOrderRow,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
)
from app.modules.sourcing.kpi.types import ReconciliationStatus, ValidationStatus
from support.kpi_cases import build_catalog, sla_rule

SUPPLIER_ID = "11111111-1111-1111-1111-111111111111"
REQUISITION_ID = "22222222-2222-2222-2222-222222222222"
QUOTE_ID = "33333333-3333-3333-3333-333333333333"
PO_ID = "44444444-4444-4444-4444-444444444444"
DELIVERY_ID = "55555555-5555-5555-5555-555555555555"

ORIGIN_SOURCE_ID = "erp_master_data"
SUPPLIER_EXTERNAL_ID = "SUP-1"

ANALYTICS_TABLES: tuple[str, ...] = (
    "agg_operational_risks",
    "agg_sla_compliance",
    "agg_supplier_performance",
    "agg_operational_kpis",
    "fact_deliveries",
    "fact_quarantined_records",
    "fact_purchase_orders",
    "fact_quotes",
    "fact_requisitions",
    "dim_suppliers",
    "refresh_runs",
)


def claim(job_id: uuid.UUID, payload: dict[str, object] | None = None) -> JobClaim:
    return JobClaim(
        job_id=job_id,
        job_type="sourcing.analytics_refresh",
        payload={} if payload is None else payload,
        attempt_number=1,
        max_attempts=3,
        correlation_id=None,
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )


def snapshot() -> KpiInputsSnapshot:
    return KpiInputsSnapshot(
        suppliers=[
            SupplierRow(
                id=SUPPLIER_ID,
                origin_source_id=ORIGIN_SOURCE_ID,
                origin_external_record_id=SUPPLIER_EXTERNAL_ID,
                name="Acme",
                country="ES",
                category="IT",
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        ],
        requisitions=[
            RequisitionRow(
                id=REQUISITION_ID,
                supplier_id=SUPPLIER_ID,
                requested_on=date(2026, 1, 2),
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
                quoted_on=date(2026, 1, 5),
                lead_time_days=10,
                amount=Decimal("100.0000"),
                currency="EUR",
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        ],
        purchase_orders=[
            PurchaseOrderRow(
                id=PO_ID,
                supplier_id=SUPPLIER_ID,
                requisition_id=REQUISITION_ID,
                ordered_on=date(2026, 1, 6),
                committed_delivery_date=date(2026, 1, 15),
                status="OPEN",
                total_amount=Decimal("120.0000"),
                currency="EUR",
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        ],
        deliveries=[
            DeliveryRow(
                id=DELIVERY_ID,
                purchase_order_id=PO_ID,
                delivered_on=date(2026, 1, 14),
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        ],
    )


def inputs(snapshot_override: KpiInputsSnapshot | None = None) -> CuratedInputs:
    return CuratedInputs(
        snapshot=snapshot() if snapshot_override is None else snapshot_override,
        numbers=DocumentNumbers(
            requisitions={REQUISITION_ID: "REQ-1"},
            quotes={QUOTE_ID: "QUO-1"},
            purchase_orders={PO_ID: "PO-1"},
            deliveries={DELIVERY_ID: "DLV-1"},
            needed_by={REQUISITION_ID: date(2026, 1, 20)},
            origin_source_ids={
                ("supplier", SUPPLIER_ID): ORIGIN_SOURCE_ID,
                ("requisition", REQUISITION_ID): ORIGIN_SOURCE_ID,
                ("quote", QUOTE_ID): ORIGIN_SOURCE_ID,
                ("purchase_order", PO_ID): ORIGIN_SOURCE_ID,
                ("delivery", DELIVERY_ID): ORIGIN_SOURCE_ID,
            },
        ),
        quarantined_records=[
            QuarantinedRecord(
                id="66666666-6666-6666-6666-666666666666",
                entity_type="supplier",
                received_at=datetime(2026, 1, 10, 12, tzinfo=UTC),
            )
        ],
        warning_by_entity={},
        unresolved_by_entity={},
        ambiguous_by_entity={},
    )


def catalog() -> SlaCatalog:
    return build_catalog(
        sla_rule(
            sla_id="SLA-OTD-1",
            metric="OTD_RATE",
            target="0.9",
            scope={
                "type": "supplier",
                "origin_source_id": ORIGIN_SOURCE_ID,
                "supplier_external_id": SUPPLIER_EXTERNAL_ID,
            },
        ),
        sla_rule(
            sla_id="SLA-LEAD-1",
            metric="MAX_LEAD_TIME_DAYS",
            target="10",
            scope={"type": "category", "category": "IT"},
        ),
    )


def handler(
    engine: Engine,
    *,
    inputs_override: CuratedInputs | None = None,
    catalog_override: SlaCatalog | None = None,
    use_default_catalog: bool = True,
    budget_seconds: int = 240,
) -> AnalyticsRefreshHandler:
    resolved_catalog = catalog() if use_default_catalog else catalog_override
    return AnalyticsRefreshHandler(
        store=PostgresAnalyticsStore(engine),
        sla_catalog=resolved_catalog,
        read_inputs=lambda: inputs() if inputs_override is None else inputs_override,
        budget_seconds=budget_seconds,
    )


__all__ = [
    "ANALYTICS_TABLES",
    "DELIVERY_ID",
    "ORIGIN_SOURCE_ID",
    "PO_ID",
    "QUOTE_ID",
    "REQUISITION_ID",
    "SUPPLIER_EXTERNAL_ID",
    "SUPPLIER_ID",
    "catalog",
    "claim",
    "handler",
    "inputs",
    "snapshot",
]
