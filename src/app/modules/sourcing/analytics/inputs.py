"""Read-only curated queries mapped onto SDD 002's typed input contract.

Governed by:
- SDD 003 §3.3 / plan §1.6: curated values are passed through, never parsed,
  normalized, defaulted, or dropped by the analytics layer.
- SDD 002 §1.4: the typed row contract and its enum statuses.
- INV-006: this module only reads `sourcing`; it never writes curated state.

Rows the curated schema holds but a calculation cannot use are passed through
with `None` so SDD 002 can account for them in its exclusion counts.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Final

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.modules.sourcing.kpi import (
    DeliveryRow,
    KpiContractError,
    KpiInputsSnapshot,
    PurchaseOrderRow,
    QualitySnapshot,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
)
from app.modules.sourcing.kpi.types import ReconciliationStatus, ValidationStatus
from app.modules.sourcing.persistence.models import (
    DeliveryModel,
    PurchaseOrderModel,
    QuoteModel,
    RequisitionModel,
    SourceRecordModel,
    SupplierModel,
)

_CURATED_MODELS: Final[tuple[tuple[type[Any], str], ...]] = (
    (SupplierModel, "supplier"),
    (RequisitionModel, "requisition"),
    (QuoteModel, "quote"),
    (PurchaseOrderModel, "purchase_order"),
    (DeliveryModel, "delivery"),
)


@dataclass(frozen=True)
class QuarantinedRecord:
    """One quarantined source record, kept for period-scoped quality counts."""

    id: str
    entity_type: str
    received_at: datetime


@dataclass(frozen=True)
class DocumentNumbers:
    """Additional curated fields not carried by SDD 002's input rows."""

    requisitions: Mapping[str, str | None]
    quotes: Mapping[str, str | None]
    purchase_orders: Mapping[str, str | None]
    deliveries: Mapping[str, str | None]
    needed_by: Mapping[str, date | None]
    origin_source_ids: Mapping[tuple[str, str], str]

    def origin_source_id(self, entity: str, entity_id: str) -> str:
        """Return the curated origin source id for one entity row."""
        return self.origin_source_ids[(entity, entity_id)]


@dataclass(frozen=True)
class CuratedInputs:
    """Curated snapshot plus the fixed-at-cutoff and period-scoped quality counts."""

    snapshot: KpiInputsSnapshot
    numbers: DocumentNumbers
    quarantined_records: Sequence[QuarantinedRecord]
    warning_by_entity: Mapping[str, int]
    unresolved_by_entity: Mapping[str, int]
    ambiguous_by_entity: Mapping[str, int]

    def quality_for(self, period_start_date: date, period_end_date: date) -> QualitySnapshot:
        """Build a quality snapshot with quarantine counts limited to the period."""
        quarantined: dict[str, int] = {}
        for record in self.quarantined_records:
            anchored = record.received_at.astimezone(UTC).date()
            if period_start_date <= anchored <= period_end_date:
                quarantined[record.entity_type] = quarantined.get(record.entity_type, 0) + 1
        return QualitySnapshot(
            quarantined_by_entity=quarantined,
            warning_by_entity=dict(self.warning_by_entity),
            unresolved_by_entity=dict(self.unresolved_by_entity),
            ambiguous_by_entity=dict(self.ambiguous_by_entity),
        )


def read_curated_inputs(engine: Engine) -> CuratedInputs:
    """Load the curated snapshot and quality counts in one short read session."""
    with Session(engine, expire_on_commit=False) as session:
        suppliers = session.scalars(sa.select(SupplierModel).order_by(SupplierModel.id)).all()
        requisitions = session.scalars(
            sa.select(RequisitionModel).order_by(RequisitionModel.id)
        ).all()
        quotes = session.scalars(sa.select(QuoteModel).order_by(QuoteModel.id)).all()
        purchase_orders = session.scalars(
            sa.select(PurchaseOrderModel).order_by(PurchaseOrderModel.id)
        ).all()
        deliveries = session.scalars(sa.select(DeliveryModel).order_by(DeliveryModel.id)).all()

        quarantined = [
            QuarantinedRecord(
                id=str(record.id),
                entity_type=record.entity_type,
                received_at=_as_utc(record.received_at),
            )
            for record in session.scalars(
                sa.select(SourceRecordModel)
                .where(SourceRecordModel.validation_status == ValidationStatus.QUARANTINED.value)
                .order_by(SourceRecordModel.received_at, SourceRecordModel.id)
            ).all()
        ]
        warning_by_entity = _status_counts(
            session, ValidationStatus.WARNING.value, column="validation"
        )
        unresolved_by_entity = _status_counts(
            session, ReconciliationStatus.UNRESOLVED.value, column="reconciliation"
        )
        ambiguous_by_entity = _status_counts(
            session, ReconciliationStatus.AMBIGUOUS.value, column="reconciliation"
        )

    return CuratedInputs(
        snapshot=KpiInputsSnapshot(
            suppliers=[_supplier(row) for row in suppliers],
            requisitions=[_requisition(row) for row in requisitions],
            quotes=[_quote(row) for row in quotes],
            purchase_orders=[_purchase_order(row) for row in purchase_orders],
            deliveries=[_delivery(row) for row in deliveries],
        ),
        numbers=DocumentNumbers(
            requisitions={str(row.id): row.requisition_number for row in requisitions},
            quotes={str(row.id): row.quote_number for row in quotes},
            purchase_orders={str(row.id): row.purchase_order_number for row in purchase_orders},
            deliveries={str(row.id): row.delivery_number for row in deliveries},
            needed_by={str(row.id): row.needed_by for row in requisitions},
            origin_source_ids={("supplier", str(row.id)): row.origin_source_id for row in suppliers}
            | {("requisition", str(row.id)): row.origin_source_id for row in requisitions}
            | {("quote", str(row.id)): row.origin_source_id for row in quotes}
            | {("purchase_order", str(row.id)): row.origin_source_id for row in purchase_orders}
            | {("delivery", str(row.id)): row.origin_source_id for row in deliveries},
        ),
        quarantined_records=quarantined,
        warning_by_entity=warning_by_entity,
        unresolved_by_entity=unresolved_by_entity,
        ambiguous_by_entity=ambiguous_by_entity,
    )


def _status_counts(
    session: Session,
    status: str,
    *,
    column: str,
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for model, entity_type in _CURATED_MODELS:
        model_column = (
            model.validation_status if column == "validation" else model.reconciliation_status
        )
        value = session.scalar(
            sa.select(sa.func.count()).select_from(model).where(model_column == status)
        )
        if value:
            counts[entity_type] = int(value)
    return counts


def _supplier(row: SupplierModel) -> SupplierRow:
    return SupplierRow(
        id=str(row.id),
        origin_source_id=row.origin_source_id,
        origin_external_record_id=_required_str(
            row.origin_external_record_id, "origin_external_record_id"
        ),
        name=row.name,
        country=row.country,
        category=row.category,
        validation_status=ValidationStatus(row.validation_status),
        reconciliation_status=ReconciliationStatus(row.reconciliation_status),
    )


def _requisition(row: RequisitionModel) -> RequisitionRow:
    return RequisitionRow(
        id=str(row.id),
        supplier_id=_optional_id(row.supplier_id),
        requested_on=row.requested_on,
        status=row.status,
        validation_status=ValidationStatus(row.validation_status),
        reconciliation_status=ReconciliationStatus(row.reconciliation_status),
    )


def _quote(row: QuoteModel) -> QuoteRow:
    return QuoteRow(
        id=str(row.id),
        supplier_id=_optional_id(row.supplier_id),
        requisition_id=_optional_id(row.requisition_id),
        quoted_on=row.quoted_on,
        lead_time_days=row.lead_time_days,
        amount=row.amount,
        currency=row.currency,
        validation_status=ValidationStatus(row.validation_status),
        reconciliation_status=ReconciliationStatus(row.reconciliation_status),
    )


def _purchase_order(row: PurchaseOrderModel) -> PurchaseOrderRow:
    return PurchaseOrderRow(
        id=str(row.id),
        supplier_id=_optional_id(row.supplier_id),
        requisition_id=_optional_id(row.requisition_id),
        ordered_on=row.ordered_on,
        committed_delivery_date=row.committed_delivery_date,
        status=row.status,
        total_amount=row.total_amount,
        currency=row.currency,
        validation_status=ValidationStatus(row.validation_status),
        reconciliation_status=ReconciliationStatus(row.reconciliation_status),
    )


def _delivery(row: DeliveryModel) -> DeliveryRow:
    return DeliveryRow(
        id=str(row.id),
        purchase_order_id=_optional_id(row.purchase_order_id),
        delivered_on=row.delivered_on,
        validation_status=ValidationStatus(row.validation_status),
        reconciliation_status=ReconciliationStatus(row.reconciliation_status),
    )


def _required_str(value: object, field: str) -> str:
    if value is None:
        raise KpiContractError(
            code="KPI_MISSING_FIELD",
            message=f"Curated supplier is missing required field {field!r}.",
        )
    return str(value)


def _optional_id(value: object) -> str | None:
    return None if value is None else str(value)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


__all__ = ["CuratedInputs", "DocumentNumbers", "QuarantinedRecord", "read_curated_inputs"]
