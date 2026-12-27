"""PostgreSQL exact-lookup adapter over curated Sourcing entities (FR-CI-05).

Read-only: resolution never writes curated tables. Identifier casing uses
Sourcing's declared ``upper`` policy for business numbers.
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import Engine

from app.modules.sourcing.persistence.models import (
    DeliveryModel,
    PurchaseOrderModel,
    QuoteModel,
    RequisitionModel,
    SupplierModel,
)
from app.modules.sourcing.validation.normalize import (
    normalize_identifier,
    normalize_supplier_key,
)


class PostgresEntityLookup:
    """Exact deterministic lookup against curated sourcing tables."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def purchase_order_supplier_keys(self, po_number: str) -> list[str]:
        normalized = normalize_identifier(po_number, "upper")
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    sa.select(SupplierModel.normalized_name_key)
                    .join(
                        PurchaseOrderModel,
                        PurchaseOrderModel.supplier_id == SupplierModel.id,
                    )
                    .where(PurchaseOrderModel.purchase_order_number == normalized)
                )
                .scalars()
                .all()
            )
        return [str(row) for row in rows]

    def quote_exists(self, quote_number: str) -> bool:
        return self._exists_count(QuoteModel.quote_number, quote_number) == 1

    def requisition_exists(self, requisition_number: str) -> bool:
        return self._exists_count(RequisitionModel.requisition_number, requisition_number) == 1

    def delivery_exists(self, delivery_number: str) -> bool:
        return self._exists_count(DeliveryModel.delivery_number, delivery_number) == 1

    def supplier_keys_for_name(self, supplier_name: str) -> list[str]:
        key = normalize_supplier_key(supplier_name)
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    sa.select(SupplierModel.normalized_name_key).where(
                        SupplierModel.normalized_name_key == key
                    )
                )
                .scalars()
                .all()
            )
        return [str(row) for row in rows]

    def _exists_count(self, column: Any, value: str) -> int:
        normalized = normalize_identifier(value, "upper")
        with self._engine.connect() as connection:
            count = connection.execute(
                sa.select(sa.func.count()).select_from(
                    sa.select(sa.literal(1)).where(column == normalized).subquery()
                )
            ).scalar_one()
        return int(count)


__all__ = ["PostgresEntityLookup"]
