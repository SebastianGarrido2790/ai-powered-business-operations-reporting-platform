"""Reusable builders and hand-computed fixtures for SDD 002 KPI tests."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from app.modules.sourcing.config.slas import SlaCatalog, SlaRule
from app.modules.sourcing.kpi import (
    KpiBundle,
    KpiInputsSnapshot,
    KpiResult,
    Period,
    QualitySnapshot,
    SlaEvaluation,
)

PERIOD = Period(
    start=date(2026, 1, 1),
    end=date(2026, 1, 31),
    cutoff=datetime(2026, 1, 31, 23, 59, tzinfo=UTC),
)


def supplier(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "s1",
        "origin_source_id": "erp_master_data",
        "origin_external_record_id": "SUP-1",
        "name": "Acme",
        "country": "ES",
        "category": "IT",
        "validation_status": "VALID",
        "reconciliation_status": "CONFIRMED",
    }
    row.update(overrides)
    return row


def requisition(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "r1",
        "supplier_id": "s1",
        "requested_on": date(2026, 1, 2),
        "status": "OPEN",
        "validation_status": "VALID",
        "reconciliation_status": "CONFIRMED",
    }
    row.update(overrides)
    return row


def quote(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "q1",
        "supplier_id": "s1",
        "requisition_id": "r1",
        "quoted_on": date(2026, 1, 5),
        "lead_time_days": 10,
        "amount": Decimal("100.00"),
        "currency": "EUR",
        "validation_status": "VALID",
        "reconciliation_status": "CONFIRMED",
    }
    row.update(overrides)
    return row


def purchase_order(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "p1",
        "supplier_id": "s1",
        "requisition_id": "r1",
        "ordered_on": date(2026, 1, 6),
        "committed_delivery_date": date(2026, 1, 15),
        "status": "OPEN",
        "total_amount": Decimal("120.00"),
        "currency": "EUR",
        "validation_status": "VALID",
        "reconciliation_status": "CONFIRMED",
    }
    row.update(overrides)
    return row


def delivery(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "d1",
        "purchase_order_id": "p1",
        "delivered_on": date(2026, 1, 14),
        "validation_status": "VALID",
        "reconciliation_status": "CONFIRMED",
    }
    row.update(overrides)
    return row


def inputs(
    *,
    suppliers: list[dict[str, Any]] | None = None,
    requisitions: list[dict[str, Any]] | None = None,
    quotes: list[dict[str, Any]] | None = None,
    purchase_orders: list[dict[str, Any]] | None = None,
    deliveries: list[dict[str, Any]] | None = None,
) -> KpiInputsSnapshot:
    return KpiInputsSnapshot.from_curated(
        suppliers=suppliers or [],
        requisitions=requisitions or [],
        quotes=quotes or [],
        purchase_orders=purchase_orders or [],
        deliveries=deliveries or [],
    )


def quality(
    *,
    quarantined: dict[str, int] | None = None,
    warning: dict[str, int] | None = None,
    unresolved: dict[str, int] | None = None,
    ambiguous: dict[str, int] | None = None,
) -> QualitySnapshot:
    return QualitySnapshot(
        quarantined_by_entity=quarantined or {},
        warning_by_entity=warning or {},
        unresolved_by_entity=unresolved or {},
        ambiguous_by_entity=ambiguous or {},
    )


def sla_rule(
    *,
    sla_id: str = "SLA-1",
    scope: dict[str, Any] | None = None,
    metric: str = "OTD_RATE",
    target: str = "0.95",
    effective_from: str = "2026-01-01",
    effective_to: str | None = None,
    owner: str = "Operations",
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "sla_id": sla_id,
        "scope": scope
        or {
            "type": "supplier",
            "origin_source_id": "erp_master_data",
            "supplier_external_id": "SUP-1",
        },
        "metric": metric,
        "target": target,
        "effective_from": effective_from,
        "owner": owner,
    }
    if effective_to is not None:
        payload["effective_to"] = effective_to
    return payload


def build_catalog(*rules: dict[str, Any]) -> SlaCatalog:
    parsed = tuple(SlaRule.model_validate(item) for item in rules)
    return SlaCatalog(
        version=1,
        catalog_version="1.0.0",
        rules=parsed,
        catalog_hash="0" * 64,
        resolved_version="1.0.0+000000000000",
    )


def empty_catalog() -> SlaCatalog:
    return build_catalog()


def find(
    bundle: KpiBundle,
    code: str,
    *,
    supplier_id: str | None = None,
    currency: str | None = None,
) -> KpiResult:
    matches = [
        result
        for result in bundle.results
        if result.kpi_code == code
        and result.supplier_id == supplier_id
        and result.currency == currency
    ]
    assert len(matches) == 1, f"expected one {code} row, found {len(matches)}"
    return matches[0]


def case(bundle: KpiBundle, supplier_id: str, metric: str) -> SlaEvaluation:
    matches = [
        item
        for item in bundle.sla_evaluations
        if item.supplier_id == supplier_id and item.metric == metric
    ]
    assert len(matches) == 1, f"expected one {metric} case, found {len(matches)}"
    return matches[0]
