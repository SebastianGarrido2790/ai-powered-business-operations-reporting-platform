"""Typed inputs mirroring curated columns; pure adapter from CuratedEntity snapshots.

Governed by:
- SDD 002 §1.4: input contract and adapter.
- M2-D05: dates, decimals, ISO currencies; no conversion or guessing.
- INV-010: deterministic testable business rules.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from .errors import KpiContractError
from .facts import require_date, require_int
from .types import ReconciliationStatus, ValidationStatus


@dataclass(frozen=True)
class SupplierRow:
    id: str
    origin_source_id: str
    origin_external_record_id: str
    name: str | None
    country: str | None
    category: str | None
    validation_status: ValidationStatus
    reconciliation_status: ReconciliationStatus


@dataclass(frozen=True)
class RequisitionRow:
    id: str
    supplier_id: str | None
    requested_on: date | None
    status: str | None
    validation_status: ValidationStatus
    reconciliation_status: ReconciliationStatus


@dataclass(frozen=True)
class QuoteRow:
    id: str
    supplier_id: str | None
    requisition_id: str | None
    quoted_on: date | None
    lead_time_days: int | None
    amount: Decimal | None
    currency: str | None
    validation_status: ValidationStatus
    reconciliation_status: ReconciliationStatus


@dataclass(frozen=True)
class PurchaseOrderRow:
    id: str
    supplier_id: str | None
    requisition_id: str | None
    ordered_on: date | None
    committed_delivery_date: date | None
    status: str | None
    total_amount: Decimal | None
    currency: str | None
    validation_status: ValidationStatus
    reconciliation_status: ReconciliationStatus


@dataclass(frozen=True)
class DeliveryRow:
    id: str
    purchase_order_id: str | None
    delivered_on: date | None
    validation_status: ValidationStatus
    reconciliation_status: ReconciliationStatus


@dataclass(frozen=True)
class KpiInputsSnapshot:
    """Typed, order-independent view over curated snapshots."""

    suppliers: Sequence[SupplierRow]
    requisitions: Sequence[RequisitionRow]
    quotes: Sequence[QuoteRow]
    purchase_orders: Sequence[PurchaseOrderRow]
    deliveries: Sequence[DeliveryRow]

    @classmethod
    def from_curated(
        cls,
        *,
        suppliers: Sequence[Mapping[str, Any]],
        requisitions: Sequence[Mapping[str, Any]],
        quotes: Sequence[Mapping[str, Any]],
        purchase_orders: Sequence[Mapping[str, Any]],
        deliveries: Sequence[Mapping[str, Any]],
    ) -> KpiInputsSnapshot:
        """Copy known keys, keep absent values None, reject wrong types."""
        return cls(
            suppliers=_supplier_rows(suppliers),
            requisitions=_requisition_rows(requisitions),
            quotes=_quote_rows(quotes),
            purchase_orders=_purchase_order_rows(purchase_orders),
            deliveries=_delivery_rows(deliveries),
        )


def _supplier_rows(rows: Sequence[Mapping[str, Any]]) -> list[SupplierRow]:
    out: list[SupplierRow] = []
    for row in rows:
        out.append(
            SupplierRow(
                id=_require_id(row),
                origin_source_id=_require_str(row, "origin_source_id"),
                origin_external_record_id=_require_str(row, "origin_external_record_id"),
                name=_optional_str(row, "name"),
                country=_optional_str(row, "country"),
                category=_optional_str(row, "category"),
                validation_status=_require_validation_status(row),
                reconciliation_status=_require_reconciliation_status(row),
            )
        )
    return sorted(out, key=lambda r: r.id)


def _requisition_rows(rows: Sequence[Mapping[str, Any]]) -> list[RequisitionRow]:
    out: list[RequisitionRow] = []
    for row in rows:
        out.append(
            RequisitionRow(
                id=_require_id(row),
                supplier_id=_optional_str(row, "supplier_id"),
                requested_on=require_date(row.get("requested_on"), "requested_on"),
                status=_optional_str(row, "status"),
                validation_status=_require_validation_status(row),
                reconciliation_status=_require_reconciliation_status(row),
            )
        )
    return sorted(out, key=lambda r: r.id)


def _quote_rows(rows: Sequence[Mapping[str, Any]]) -> list[QuoteRow]:
    out: list[QuoteRow] = []
    for row in rows:
        out.append(
            QuoteRow(
                id=_require_id(row),
                supplier_id=_optional_str(row, "supplier_id"),
                requisition_id=_optional_str(row, "requisition_id"),
                quoted_on=require_date(row.get("quoted_on"), "quoted_on"),
                lead_time_days=require_int(row.get("lead_time_days"), "lead_time_days"),
                amount=_optional_decimal(row, "amount"),
                currency=_optional_str(row, "currency"),
                validation_status=_require_validation_status(row),
                reconciliation_status=_require_reconciliation_status(row),
            )
        )
    return sorted(out, key=lambda r: r.id)


def _purchase_order_rows(rows: Sequence[Mapping[str, Any]]) -> list[PurchaseOrderRow]:
    out: list[PurchaseOrderRow] = []
    for row in rows:
        out.append(
            PurchaseOrderRow(
                id=_require_id(row),
                supplier_id=_optional_str(row, "supplier_id"),
                requisition_id=_optional_str(row, "requisition_id"),
                ordered_on=require_date(row.get("ordered_on"), "ordered_on"),
                committed_delivery_date=require_date(
                    row.get("committed_delivery_date"), "committed_delivery_date"
                ),
                status=_optional_str(row, "status"),
                total_amount=_optional_decimal(row, "total_amount"),
                currency=_optional_str(row, "currency"),
                validation_status=_require_validation_status(row),
                reconciliation_status=_require_reconciliation_status(row),
            )
        )
    return sorted(out, key=lambda r: r.id)


def _delivery_rows(rows: Sequence[Mapping[str, Any]]) -> list[DeliveryRow]:
    out: list[DeliveryRow] = []
    for row in rows:
        out.append(
            DeliveryRow(
                id=_require_id(row),
                purchase_order_id=_optional_str(row, "purchase_order_id"),
                delivered_on=require_date(row.get("delivered_on"), "delivered_on"),
                validation_status=_require_validation_status(row),
                reconciliation_status=_require_reconciliation_status(row),
            )
        )
    return sorted(out, key=lambda r: r.id)


def _require_id(row: Mapping[str, Any]) -> str:
    value = row.get("id")
    if value is None:
        raise KpiContractError(code="KPI_MISSING_ID", message="Curated row is missing 'id'.")
    return str(value)


def _require_str(row: Mapping[str, Any], field: str) -> str:
    value = row.get(field)
    if value is None:
        raise KpiContractError(
            code="KPI_MISSING_FIELD",
            message=f"Curated row is missing required field {field!r}.",
        )
    return str(value)


def _optional_str(row: Mapping[str, Any], field: str) -> str | None:
    value = row.get(field)
    return None if value is None else str(value)


def _optional_decimal(row: Mapping[str, Any], field: str) -> Decimal | None:
    value = row.get(field)
    if value is None:
        return None
    if isinstance(value, bool):
        raise KpiContractError(
            code="KPI_INVALID_DECIMAL_TYPE",
            message=f"Field {field!r} must be a decimal or None; got {type(value).__name__}.",
        )
    return Decimal(str(value))


def _require_validation_status(row: Mapping[str, Any]) -> ValidationStatus:
    value = row.get("validation_status")
    if not isinstance(value, str):
        raise KpiContractError(
            code="KPI_INVALID_VALIDATION_STATUS",
            message=f"Invalid validation_status {value!r}.",
        )
    try:
        return ValidationStatus(value)
    except ValueError as exc:
        raise KpiContractError(
            code="KPI_INVALID_VALIDATION_STATUS",
            message=f"Invalid validation_status {value!r}.",
        ) from exc


def _require_reconciliation_status(row: Mapping[str, Any]) -> ReconciliationStatus:
    value = row.get("reconciliation_status")
    if not isinstance(value, str):
        raise KpiContractError(
            code="KPI_INVALID_RECONCILIATION_STATUS",
            message=f"Invalid reconciliation_status {value!r}.",
        )
    try:
        return ReconciliationStatus(value)
    except ValueError as exc:
        raise KpiContractError(
            code="KPI_INVALID_RECONCILIATION_STATUS",
            message=f"Invalid reconciliation_status {value!r}.",
        ) from exc
