"""Immutable report snapshot assembly from one analytics refresh."""

from __future__ import annotations

import calendar
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy.engine import Connection
from sqlalchemy.sql.elements import ColumnElement

from app.core.reporting import DataSnapshotRef
from app.modules.sourcing.analytics.rows import build_supplier_performance_rows_from_facts
from app.modules.sourcing.analytics.tables import (
    agg_operational_kpis,
    agg_sla_compliance,
    agg_supplier_performance,
    dim_suppliers,
    fact_deliveries,
    fact_purchase_orders,
    fact_quarantined_records,
    fact_quotes,
    fact_requisitions,
)
from app.modules.sourcing.config.slas import SlaCatalog
from app.modules.sourcing.kpi import (
    KPI_CATALOG_VERSION,
    DeliveryRow,
    KpiInputsSnapshot,
    Period,
    PurchaseOrderRow,
    QualitySnapshot,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
    evaluate,
)
from app.modules.sourcing.kpi.catalog import KPI_DEFINITIONS
from app.modules.sourcing.kpi.risk import assemble_risk_summary
from app.modules.sourcing.kpi.types import ReconciliationStatus, ValidationStatus

from .store import ReportDataUnavailable, ReportRunStore, ReportSnapshotIncomplete
from .types import ReportRun, ReportType, month_aligned

_FACT_TABLES: tuple[tuple[sa.Table, str], ...] = (
    (dim_suppliers, "supplier"),
    (fact_requisitions, "requisition"),
    (fact_quotes, "quote"),
    (fact_purchase_orders, "purchase_order"),
    (fact_deliveries, "delivery"),
)
_KPI_DEFINITIONS = {item.code.value: item for item in KPI_DEFINITIONS}
_RISK_KPI_CODES = frozenset({"LATE_DELIVERY_COUNT", "OVERDUE_PO_COUNT", "SLA_BREACH_COUNT"})
_MAX_EVIDENCE_REFS = 200


@dataclass(frozen=True)
class GeneratedReportSnapshot:
    """Snapshot content and the actual analytics refresh selected at generation."""

    data_snapshot: DataSnapshotRef
    kpi_snapshot: dict[str, Any]
    risk_summary: dict[str, Any]
    evidence_refs: dict[str, Any]


class ReportSnapshotBuilder:
    """Build a report only from the complete, current analytics snapshot."""

    def __init__(self, *, sla_catalog: SlaCatalog | None) -> None:
        self._sla_catalog = sla_catalog

    def build(
        self,
        connection: Connection,
        report: ReportRun,
        *,
        budget_check: Callable[[], None],
    ) -> GeneratedReportSnapshot:
        refresh = ReportRunStore.latest_refresh(connection, period_end=report.period.period_end)
        if refresh is None:
            raise ReportDataUnavailable("No successful analytics refresh covers the report period.")
        if not bool(refresh["reporting_inputs_complete"]):
            raise ReportSnapshotIncomplete("A complete analytics snapshot is required.")

        refresh_id = cast(uuid.UUID, refresh["refresh_run_id"])
        cutoff = cast(datetime, refresh["data_cutoff_at"])
        source = DataSnapshotRef(
            snapshot_id=refresh_id,
            data_cutoff_at=cutoff,
            kpi_catalog_version=str(refresh["kpi_catalog_version"]),
            sla_catalog_version=(
                None
                if refresh["sla_catalog_version"] is None
                else str(refresh["sla_catalog_version"])
            ),
        )
        budget_check()

        if _uses_monthly_aggregates(report):
            if source.kpi_catalog_version != KPI_CATALOG_VERSION:
                raise ReportSnapshotIncomplete("The KPI catalog differs from this report builder.")
            kpi_snapshot, risks = self._build_from_aggregates(
                connection,
                report,
                refresh_id=refresh_id,
                cutoff=cutoff,
                kpi_catalog_version=source.kpi_catalog_version,
                sla_catalog_version=source.sla_catalog_version,
                budget_check=budget_check,
            )
        else:
            kpi_snapshot, risks = self._build_from_facts(
                connection,
                report,
                refresh_id=refresh_id,
                cutoff=cutoff,
                kpi_catalog_version=source.kpi_catalog_version,
                sla_catalog_version=source.sla_catalog_version,
                budget_check=budget_check,
            )

        return GeneratedReportSnapshot(
            data_snapshot=source,
            kpi_snapshot=kpi_snapshot,
            risk_summary=risks,
            evidence_refs=_evidence_refs(risks),
        )

    def _build_from_aggregates(
        self,
        connection: Connection,
        report: ReportRun,
        *,
        refresh_id: uuid.UUID,
        cutoff: datetime,
        kpi_catalog_version: str,
        sla_catalog_version: str | None,
        budget_check: Callable[[], None],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        period = report.period
        kpi_rows = _read_aggregate_rows(
            connection,
            agg_operational_kpis,
            refresh_id=refresh_id,
            period=period,
        )
        supplier_rows = _read_aggregate_rows(
            connection,
            agg_supplier_performance,
            refresh_id=refresh_id,
            period=period,
        )
        sla_rows = _read_aggregate_rows(
            connection,
            agg_sla_compliance,
            refresh_id=refresh_id,
            period=period,
        )
        if any(row["kpi_catalog_version"] != kpi_catalog_version for row in kpi_rows):
            raise ReportSnapshotIncomplete("Stored KPI rows do not match their refresh lineage.")
        if any(row["kpi_catalog_version"] != kpi_catalog_version for row in supplier_rows):
            raise ReportSnapshotIncomplete("Stored supplier rows do not match their KPI lineage.")
        if any(row["sla_catalog_version"] != sla_catalog_version for row in supplier_rows):
            raise ReportSnapshotIncomplete("Stored supplier rows do not match their SLA lineage.")
        if any(row["sla_catalog_version"] != sla_catalog_version for row in sla_rows):
            raise ReportSnapshotIncomplete("Stored SLA rows do not match their refresh lineage.")
        budget_check()

        quality_counts = _quality_counts(connection, refresh_id=refresh_id)
        risks_by_period: list[dict[str, Any]] = []
        for month_start, month_end in _month_spans(period.period_start, period.period_end):
            month_kpis = [
                row
                for row in kpi_rows
                if row["period_start"] == month_start and row["period_end"] == month_end
            ]
            quarantined = _quarantine_counts(
                connection,
                refresh_id=refresh_id,
                start=month_start,
                end=month_end,
            )
            risk = _risk_from_aggregate_kpis(
                month_kpis,
                start=month_start,
                end=month_end,
                cutoff=cutoff,
                quality_counts=quality_counts,
                quarantine_counts=quarantined,
            )
            risks_by_period.append(_json_safe(asdict(risk)))
            budget_check()

        if report.supplier_id is not None:
            selected_supplier = str(report.supplier_id)
            kpi_rows = [
                row for row in kpi_rows if _id_text(row.get("supplier_id")) == selected_supplier
            ]
            supplier_rows = [
                row
                for row in supplier_rows
                if _id_text(row.get("supplier_id")) == selected_supplier
            ]
            sla_rows = [
                row for row in sla_rows if _id_text(row.get("supplier_id")) == selected_supplier
            ]

        snapshot = {
            "report_type": report.report_type.value,
            "period_start": period.period_start.isoformat(),
            "period_end": period.period_end.isoformat(),
            "scope": _scope(report),
            "kpi_catalog_version": kpi_catalog_version,
            "kpis": [_aggregate_kpi(row) for row in kpi_rows],
            "supplier_performance": [_json_safe(dict(row)) for row in supplier_rows],
            "sla_compliance": [_json_safe(dict(row)) for row in sla_rows],
            "data_quality": [
                {
                    "period_start": risk["period_start"],
                    "period_end": risk["period_end"],
                    "quarantined_by_entity": quarantined,
                    "warning_by_entity": quality_counts["warning"],
                    "unresolved_by_entity": quality_counts["unresolved"],
                    "ambiguous_by_entity": quality_counts["ambiguous"],
                }
                for risk, quarantined in zip(
                    risks_by_period,
                    [
                        _quarantine_counts(
                            connection,
                            refresh_id=refresh_id,
                            start=start,
                            end=end,
                        )
                        for start, end in _month_spans(period.period_start, period.period_end)
                    ],
                    strict=True,
                )
            ],
        }
        risks = (
            risks_by_period[0]
            if len(risks_by_period) == 1
            else {"scope": "global", "period_summaries": risks_by_period}
        )
        risks["scope"] = "global"
        return _json_safe(snapshot), _json_safe(risks)

    def _build_from_facts(
        self,
        connection: Connection,
        report: ReportRun,
        *,
        refresh_id: uuid.UUID,
        cutoff: datetime,
        kpi_catalog_version: str,
        sla_catalog_version: str | None,
        budget_check: Callable[[], None],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if self._sla_catalog is None:
            raise ReportSnapshotIncomplete("The SLA catalog is unavailable for custom evaluation.")
        if kpi_catalog_version != KPI_CATALOG_VERSION:
            raise ReportSnapshotIncomplete("The KPI catalog differs from the analytics refresh.")
        if sla_catalog_version != self._sla_catalog.resolved_version:
            raise ReportSnapshotIncomplete("The SLA catalog differs from the analytics refresh.")

        inputs, facts = _read_fact_inputs(
            connection,
            refresh_id=refresh_id,
            period_start=report.period.period_start,
            period_end=report.period.period_end,
            budget_check=budget_check,
        )
        if report.supplier_id is not None and str(report.supplier_id) not in {
            row.id for row in inputs.suppliers
        }:
            raise ReportDataUnavailable(
                "The requested supplier is absent from the analytics snapshot."
            )

        quality = _quality_snapshot(
            connection,
            refresh_id=refresh_id,
            period_start=report.period.period_start,
            period_end=report.period.period_end,
        )
        bundle = evaluate(
            inputs,
            period=Period(
                start=report.period.period_start,
                end=report.period.period_end,
                cutoff=cutoff,
            ),
            sla_catalog=self._sla_catalog,
            quality=quality,
        )
        budget_check()

        results = list(bundle.results)
        sla_cases = list(bundle.sla_evaluations)
        if report.supplier_id is not None:
            supplier_key = str(report.supplier_id)
            results = [item for item in results if item.supplier_id == supplier_key]
            sla_cases = [item for item in sla_cases if item.supplier_id == supplier_key]

        suppliers_by_id = {row.id: row for row in inputs.suppliers}
        purchase_orders_by_id = {row.id: row for row in inputs.purchase_orders}
        performance = build_supplier_performance_rows_from_facts(
            bundle=bundle,
            suppliers=suppliers_by_id,
            purchase_orders=purchase_orders_by_id,
            delivery_facts=facts["delivery"],
            catalog=self._sla_catalog,
            refresh_run_id=refresh_id,
            cutoff=cutoff,
            period_kind="ON_DEMAND",
        )
        if report.supplier_id is not None:
            performance = [
                row for row in performance if str(row["supplier_id"]) == str(report.supplier_id)
            ]

        snapshot = {
            "report_type": report.report_type.value,
            "period_start": report.period.period_start.isoformat(),
            "period_end": report.period.period_end.isoformat(),
            "scope": _scope(report),
            "kpi_catalog_version": KPI_CATALOG_VERSION,
            "kpis": [_kpi_result(item) for item in results],
            "supplier_performance": [_json_safe(row) for row in performance],
            "sla_compliance": [_json_safe(asdict(item)) for item in sla_cases],
            "data_quality": (
                None if bundle.data_quality is None else _json_safe(asdict(bundle.data_quality))
            ),
        }
        risk = _json_safe(asdict(bundle.risk_summary)) if bundle.risk_summary is not None else {}
        risk["scope"] = "global"
        return _json_safe(snapshot), risk


def _uses_monthly_aggregates(report: ReportRun) -> bool:
    return report.report_type is ReportType.MONTHLY_EXECUTIVE_SUMMARY or (
        report.report_type is ReportType.ON_DEMAND and month_aligned(report.period)
    )


def _read_aggregate_rows(
    connection: Connection,
    table: sa.Table,
    *,
    refresh_id: uuid.UUID,
    period: Any,
) -> list[Mapping[str, Any]]:
    order_columns: list[sa.ColumnElement[Any]] = [
        table.c.period_start,
        table.c.period_end,
    ]
    if table.name == "agg_operational_kpis":
        order_columns.extend((table.c.kpi_code, table.c.supplier_id, table.c.currency))
    elif table.name == "agg_supplier_performance":
        order_columns.append(table.c.supplier_id)
    elif table.name == "agg_sla_compliance":
        order_columns.extend((table.c.supplier_id, table.c.metric))
    rows = connection.execute(
        sa.select(table)
        .where(
            table.c.refresh_run_id == refresh_id,
            table.c.period_kind == "MONTH",
            table.c.period_start >= period.period_start,
            table.c.period_end <= period.period_end,
        )
        .order_by(*order_columns)
    ).mappings()
    return cast(list[Mapping[str, Any]], rows.all())


def _read_fact_inputs(
    connection: Connection,
    *,
    refresh_id: uuid.UUID,
    period_start: date,
    period_end: date,
    budget_check: Callable[[], None],
) -> tuple[KpiInputsSnapshot, dict[str, list[Mapping[str, Any]]]]:
    facts: dict[str, list[Mapping[str, Any]]] = {}
    for table, entity in _FACT_TABLES:
        _assert_validation_status_complete(connection, table, refresh_id)
        if entity == "supplier":
            reconciliation_missing = connection.execute(
                sa.select(sa.func.count())
                .select_from(table)
                .where(
                    table.c.refresh_run_id == refresh_id,
                    table.c.reconciliation_status.is_(None),
                )
            ).scalar_one()
            if reconciliation_missing:
                raise ReportSnapshotIncomplete("Supplier fact reconciliation status is missing.")
        if entity == "supplier":
            condition: ColumnElement[bool] = sa.true()
        else:
            anchor = {
                "requisition": fact_requisitions.c.requested_on,
                "quote": fact_quotes.c.quoted_on,
                "purchase_order": fact_purchase_orders.c.ordered_on,
                "delivery": fact_deliveries.c.delivered_on,
            }[entity]
            condition = sa.or_(
                anchor.is_(None),
                anchor.between(period_start, period_end),
            )
        facts[entity] = _read_fact_rows(
            connection,
            table=table,
            refresh_id=refresh_id,
            condition=condition,
        )
        budget_check()

    # SDD 002 link rules inspect related rows even when those rows fall outside
    # the report period. Load only the bounded period rows plus the link closure
    # they require, then let evaluate(...) apply the authoritative predicates.
    period_requisitions = facts["requisition"]
    period_quotes = facts["quote"]
    period_purchase_orders = facts["purchase_order"]
    period_deliveries = facts["delivery"]

    required_requisition_ids = {
        str(row[field])
        for row in (*period_quotes, *period_purchase_orders)
        for field in ("requisition_id",)
        if row[field] is not None
    }
    if required_requisition_ids:
        context_requisitions = _read_fact_rows(
            connection,
            table=fact_requisitions,
            refresh_id=refresh_id,
            condition=fact_requisitions.c.id.in_(required_requisition_ids),
        )
        facts["requisition"] = _merge_rows(period_requisitions, context_requisitions)
        budget_check()

    period_requisition_ids = {str(row["id"]) for row in period_requisitions}
    period_delivery_po_ids = {
        str(row["purchase_order_id"])
        for row in period_deliveries
        if row["purchase_order_id"] is not None
    }
    related_po_conditions: list[ColumnElement[bool]] = []
    if period_requisition_ids:
        related_po_conditions.append(
            fact_purchase_orders.c.requisition_id.in_(period_requisition_ids)
        )
    if period_delivery_po_ids:
        related_po_conditions.append(fact_purchase_orders.c.id.in_(period_delivery_po_ids))
    if related_po_conditions:
        context_purchase_orders = _read_fact_rows(
            connection,
            table=fact_purchase_orders,
            refresh_id=refresh_id,
            condition=sa.or_(*related_po_conditions),
        )
        facts["purchase_order"] = _merge_rows(
            period_purchase_orders,
            context_purchase_orders,
        )
        budget_check()

    period_purchase_order_ids = {str(row["id"]) for row in period_purchase_orders}
    if period_purchase_order_ids:
        context_deliveries = _read_fact_rows(
            connection,
            table=fact_deliveries,
            refresh_id=refresh_id,
            condition=fact_deliveries.c.purchase_order_id.in_(period_purchase_order_ids),
        )
        facts["delivery"] = _merge_rows(period_deliveries, context_deliveries)
        budget_check()

    variance_keys = {
        (
            str(row["requisition_id"]),
            str(row["supplier_id"]),
            cast(str, row["currency"]),
        )
        for row in period_purchase_orders
        if row["requisition_id"] is not None
        and row["supplier_id"] is not None
        and row["currency"] is not None
    }
    variance_requisition_ids = {key[0] for key in variance_keys}
    if variance_requisition_ids:
        quote_context = _read_fact_rows(
            connection,
            table=fact_quotes,
            refresh_id=refresh_id,
            condition=fact_quotes.c.requisition_id.in_(variance_requisition_ids),
        )
        matching_quotes = [
            row
            for row in quote_context
            if (
                str(row["requisition_id"]),
                str(row["supplier_id"]),
                row["currency"],
            )
            in variance_keys
        ]
        facts["quote"] = _merge_rows(period_quotes, matching_quotes)
        budget_check()

    suppliers = [
        SupplierRow(
            id=_id_text(row["id"]),
            origin_source_id=str(row["origin_source_id"]),
            origin_external_record_id=_required_text(
                row["origin_external_record_id"], "origin_external_record_id"
            ),
            name=cast(str | None, row["name"]),
            country=cast(str | None, row["country"]),
            category=cast(str | None, row["category"]),
            validation_status=_validation_status(row["validation_status"]),
            reconciliation_status=ReconciliationStatus(str(row["reconciliation_status"])),
        )
        for row in facts["supplier"]
    ]
    requisitions = [
        RequisitionRow(
            id=_id_text(row["id"]),
            supplier_id=_optional_id(row["supplier_id"]),
            requested_on=cast(date | None, row["requested_on"]),
            status=cast(str | None, row["status"]),
            validation_status=_validation_status(row["validation_status"]),
            reconciliation_status=ReconciliationStatus(str(row["reconciliation_status"])),
        )
        for row in facts["requisition"]
    ]
    quotes = [
        QuoteRow(
            id=_id_text(row["id"]),
            supplier_id=_optional_id(row["supplier_id"]),
            requisition_id=_optional_id(row["requisition_id"]),
            quoted_on=cast(date | None, row["quoted_on"]),
            lead_time_days=cast(int | None, row["quoted_lead_time_days"]),
            amount=cast(Decimal | None, row["amount"]),
            currency=cast(str | None, row["currency"]),
            validation_status=_validation_status(row["validation_status"]),
            reconciliation_status=ReconciliationStatus(str(row["reconciliation_status"])),
        )
        for row in facts["quote"]
    ]
    purchase_orders = [
        PurchaseOrderRow(
            id=_id_text(row["id"]),
            supplier_id=_optional_id(row["supplier_id"]),
            requisition_id=_optional_id(row["requisition_id"]),
            ordered_on=cast(date | None, row["ordered_on"]),
            committed_delivery_date=cast(date | None, row["committed_delivery_date"]),
            status=cast(str | None, row["status"]),
            total_amount=cast(Decimal | None, row["total_amount"]),
            currency=cast(str | None, row["currency"]),
            validation_status=_validation_status(row["validation_status"]),
            reconciliation_status=ReconciliationStatus(str(row["reconciliation_status"])),
        )
        for row in facts["purchase_order"]
    ]
    deliveries = [
        DeliveryRow(
            id=_id_text(row["id"]),
            purchase_order_id=_optional_id(row["purchase_order_id"]),
            delivered_on=cast(date | None, row["delivered_on"]),
            validation_status=_validation_status(row["validation_status"]),
            reconciliation_status=ReconciliationStatus(str(row["reconciliation_status"])),
        )
        for row in facts["delivery"]
    ]
    return (
        KpiInputsSnapshot(
            suppliers=suppliers,
            requisitions=requisitions,
            quotes=quotes,
            purchase_orders=purchase_orders,
            deliveries=deliveries,
        ),
        facts,
    )


def _read_fact_rows(
    connection: Connection,
    *,
    table: sa.Table,
    refresh_id: uuid.UUID,
    condition: ColumnElement[bool],
) -> list[Mapping[str, Any]]:
    rows = connection.execute(
        sa.select(table).where(table.c.refresh_run_id == refresh_id, condition).order_by(table.c.id)
    ).mappings()
    return cast(list[Mapping[str, Any]], rows.all())


def _merge_rows(
    primary: Sequence[Mapping[str, Any]],
    context: Sequence[Mapping[str, Any]],
) -> list[Mapping[str, Any]]:
    return sorted(
        {str(row["id"]): row for row in (*primary, *context)}.values(),
        key=lambda row: str(row["id"]),
    )


def _assert_validation_status_complete(
    connection: Connection,
    table: sa.Table,
    refresh_id: uuid.UUID,
) -> None:
    count = connection.execute(
        sa.select(sa.func.count())
        .select_from(table)
        .where(
            table.c.refresh_run_id == refresh_id,
            table.c.validation_status.is_(None),
        )
    ).scalar_one()
    if count:
        raise ReportSnapshotIncomplete("Analytics fact validation status is missing.")


def _quality_counts(connection: Connection, *, refresh_id: uuid.UUID) -> dict[str, dict[str, int]]:
    result: dict[str, dict[str, int]] = {
        "warning": {},
        "unresolved": {},
        "ambiguous": {},
    }
    for table, entity in _FACT_TABLES:
        for key, column, value in (
            ("warning", "validation_status", ValidationStatus.WARNING.value),
            ("unresolved", "reconciliation_status", ReconciliationStatus.UNRESOLVED.value),
            ("ambiguous", "reconciliation_status", ReconciliationStatus.AMBIGUOUS.value),
        ):
            field = table.c[column]
            count = connection.execute(
                sa.select(sa.func.count())
                .select_from(table)
                .where(table.c.refresh_run_id == refresh_id, field == value)
            ).scalar_one()
            if count:
                result[key][entity] = int(count)
    return result


def _quality_snapshot(
    connection: Connection,
    *,
    refresh_id: uuid.UUID,
    period_start: date,
    period_end: date,
) -> QualitySnapshot:
    counts = _quality_counts(connection, refresh_id=refresh_id)
    quarantine = _quarantine_counts(
        connection,
        refresh_id=refresh_id,
        start=period_start,
        end=period_end,
    )
    return QualitySnapshot(
        quarantined_by_entity=quarantine,
        warning_by_entity=counts["warning"],
        unresolved_by_entity=counts["unresolved"],
        ambiguous_by_entity=counts["ambiguous"],
    )


def _quarantine_counts(
    connection: Connection,
    *,
    refresh_id: uuid.UUID,
    start: date,
    end: date,
) -> dict[str, int]:
    start_at = datetime.combine(start, time.min, tzinfo=UTC)
    end_at = datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC)
    rows = connection.execute(
        sa.select(
            fact_quarantined_records.c.entity_type,
            sa.func.count().label("count"),
        )
        .where(
            fact_quarantined_records.c.refresh_run_id == refresh_id,
            fact_quarantined_records.c.received_at >= start_at,
            fact_quarantined_records.c.received_at < end_at,
        )
        .group_by(fact_quarantined_records.c.entity_type)
    ).all()
    return {str(entity): int(count) for entity, count in rows}


def _risk_from_aggregate_kpis(
    rows: Sequence[Mapping[str, Any]],
    *,
    start: date,
    end: date,
    cutoff: datetime,
    quality_counts: Mapping[str, Mapping[str, int]],
    quarantine_counts: Mapping[str, int],
) -> Any:
    def metric_value(code: str) -> int:
        row = next(
            (
                item
                for item in rows
                if item["kpi_code"] == code
                and item["supplier_id"] is None
                and item["currency"] is None
            ),
            None,
        )
        return 0 if row is None or row["value"] is None else int(row["value"])

    def evidence(code: str) -> list[str]:
        row = next(
            (
                item
                for item in rows
                if item["kpi_code"] == code
                and item["supplier_id"] is None
                and item["currency"] is None
            ),
            None,
        )
        if row is None:
            return []
        return [_id_text(value) for value in row["evidence_entity_ids"]]

    return assemble_risk_summary(
        period_start=start,
        period_end=end,
        cutoff=cutoff,
        late_delivery_count=metric_value("LATE_DELIVERY_COUNT"),
        overdue_po_count=metric_value("OVERDUE_PO_COUNT"),
        sla_breach_count=metric_value("SLA_BREACH_COUNT"),
        quarantined_source_record_count=sum(quarantine_counts.values()),
        warning_curated_row_count=sum(quality_counts["warning"].values()),
        unresolved_link_count=sum(quality_counts["unresolved"].values()),
        ambiguous_link_count=sum(quality_counts["ambiguous"].values()),
        late_delivery_evidence=evidence("LATE_DELIVERY_COUNT"),
        overdue_po_evidence=evidence("OVERDUE_PO_COUNT"),
        sla_breach_evidence=evidence("SLA_BREACH_COUNT"),
    )


def _aggregate_kpi(row: Mapping[str, Any]) -> dict[str, Any]:
    code = str(row["kpi_code"])
    definition = _KPI_DEFINITIONS.get(code)
    return cast(
        dict[str, Any],
        _json_safe(
            {
                "kpi_code": code,
                "name": code if definition is None else definition.name,
                "owner": None if definition is None else definition.owner,
                "unit": None if definition is None else definition.unit,
                "period_start": row["period_start"],
                "period_end": row["period_end"],
                "supplier_id": row["supplier_id"],
                "supplier_name": row["supplier_name"],
                "currency": row["currency"],
                "value": row["value"],
                "numerator": row["numerator"],
                "denominator": row["denominator"],
                "eligible_count": row["eligible_count"],
                "warning_count": row["warning_included_count"],
                "excluded_unmeasurable_count": row["excluded_unmeasurable_count"],
                "unlinked_count": row["unlinked_count"],
                "evidence_entity_ids": row["evidence_entity_ids"],
                "evidence_truncated": row["evidence_truncated"],
            }
        ),
    )


def _kpi_result(result: Any) -> dict[str, Any]:
    definition = _KPI_DEFINITIONS.get(result.kpi_code)
    return cast(
        dict[str, Any],
        _json_safe(
            {
                "kpi_code": result.kpi_code,
                "name": result.kpi_code if definition is None else definition.name,
                "owner": None if definition is None else definition.owner,
                "unit": None if definition is None else definition.unit,
                "period_start": result.period_start,
                "period_end": result.period_end,
                "supplier_id": result.supplier_id,
                "supplier_name": result.supplier_name,
                "currency": result.currency,
                "value": result.value,
                "numerator": result.numerator,
                "denominator": result.denominator,
                "eligible_count": result.eligible_count,
                "warning_count": result.warning_included_count,
                "excluded_unmeasurable_count": result.excluded_unmeasurable_count,
                "unlinked_count": result.unlinked_count,
                "evidence_entity_ids": result.evidence_entity_ids,
                "evidence_truncated": result.evidence_truncated,
            }
        ),
    )


def _month_spans(start: date, end: date) -> list[tuple[date, date]]:
    cursor = date(start.year, start.month, 1)
    spans: list[tuple[date, date]] = []
    while cursor <= end:
        month_end = date(
            cursor.year, cursor.month, calendar.monthrange(cursor.year, cursor.month)[1]
        )
        spans.append((cursor, month_end))
        cursor = date(
            cursor.year + (cursor.month == 12), 1 if cursor.month == 12 else cursor.month + 1, 1
        )
    return spans


def _scope(report: ReportRun) -> dict[str, str]:
    if report.supplier_id is None:
        return {"type": "global"}
    return {"type": "supplier", "supplier_id": str(report.supplier_id), "risk_scope": "global"}


def _evidence_refs(risk_summary: Mapping[str, Any]) -> dict[str, Any]:
    categories = (
        ("late_deliveries", "late_delivery_evidence"),
        ("overdue_purchase_orders", "overdue_po_evidence"),
        ("sla_breaches", "sla_breach_evidence"),
    )
    grouped: dict[str, list[str]] = {name: [] for name, _ in categories}
    if "period_summaries" in risk_summary:
        summaries = cast(Sequence[Mapping[str, Any]], risk_summary["period_summaries"])
    else:
        summaries = [risk_summary]
    entries: list[tuple[str, str]] = []
    for summary in summaries:
        for category, key in categories:
            entries.extend((category, str(item)) for item in summary.get(key, ()))
    for category, identifier in sorted(set(entries))[:_MAX_EVIDENCE_REFS]:
        grouped[category].append(identifier)
    return cast(dict[str, Any], _json_safe({"scope": "global", **grouped}))


def _id_text(value: object) -> str:
    return str(value)


def _optional_id(value: object) -> str | None:
    return None if value is None else str(value)


def _required_text(value: object, name: str) -> str:
    if value is None or not str(value).strip():
        raise ReportSnapshotIncomplete(f"Analytics fact is missing {name}.")
    return str(value)


def _validation_status(value: object) -> ValidationStatus:
    if value is None:
        raise ReportSnapshotIncomplete("Analytics fact validation status is missing.")
    try:
        return ValidationStatus(str(value))
    except ValueError as exc:
        raise ReportSnapshotIncomplete("Analytics fact validation status is invalid.") from exc


def _json_safe(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (uuid.UUID, Decimal)):
        return str(value)
    return value


__all__ = ["GeneratedReportSnapshot", "ReportSnapshotBuilder"]
