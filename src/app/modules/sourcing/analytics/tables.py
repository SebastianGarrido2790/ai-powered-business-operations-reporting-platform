"""SQLAlchemy Core metadata mirroring migration `0006_analytics_sourcing_schema`.

Governed by:
- M3-D04: analytical read models are a module-owned, rebuildable projection.
- INV-015: this metadata mirrors a hand-written migration; `create_all()` is
  never called and Alembic remains the only schema authority.

The package only inserts, deletes, and reads aggregates, so Core tables are
sufficient and cheaper than ORM identity mapping.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

SCHEMA = "analytics_sourcing"

METADATA = sa.MetaData(schema=SCHEMA)


def _uuid(name: str, *, nullable: bool = False, primary_key: bool = False) -> sa.Column[object]:
    if primary_key:
        return sa.Column(
            name,
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        )
    return sa.Column(name, postgresql.UUID(as_uuid=True), nullable=nullable)


def _snapshot_columns() -> list[sa.Column[object]]:
    return [
        _uuid("refresh_run_id"),
        sa.Column("data_cutoff_at", sa.DateTime(timezone=True), nullable=False),
    ]


def _grain_columns() -> list[sa.Column[object]]:
    return [
        sa.Column("period_kind", sa.String(length=16), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
    ]


def _count(name: str) -> sa.Column[object]:
    return sa.Column(name, sa.Integer(), nullable=False, server_default=sa.text("0"))


def _uuid_array(name: str) -> sa.Column[object]:
    return sa.Column(
        name,
        postgresql.ARRAY(postgresql.UUID(as_uuid=True)),
        nullable=False,
        server_default=sa.text("'{}'::uuid[]"),
    )


refresh_runs = sa.Table(
    "refresh_runs",
    METADATA,
    sa.Column(
        "refresh_run_id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    ),
    sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
    sa.Column("status", sa.String(length=32), nullable=False),
    sa.Column("data_cutoff_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("source_ingestion_watermark", sa.DateTime(timezone=True), nullable=True),
    sa.Column("kpi_catalog_version", sa.String(length=32), nullable=False),
    sa.Column("sla_catalog_version", sa.String(length=64), nullable=False),
    sa.Column("sla_config_hash", sa.String(length=64), nullable=False),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("duration_ms", sa.Integer(), nullable=True),
    sa.Column("row_counts", postgresql.JSONB(), nullable=True),
    sa.Column("error_code", sa.String(length=64), nullable=True),
    sa.Column("error_message", sa.Text(), nullable=True),
    sa.Column(
        "reporting_inputs_complete",
        sa.Boolean(),
        nullable=False,
        server_default=sa.text("false"),
    ),
)

dim_suppliers = sa.Table(
    "dim_suppliers",
    METADATA,
    _uuid("id", primary_key=True),
    *_snapshot_columns(),
    sa.Column("name", sa.String(length=255), nullable=True),
    sa.Column("country", sa.String(length=3), nullable=True),
    sa.Column("category", sa.String(length=100), nullable=True),
    sa.Column("origin_source_id", sa.String(length=100), nullable=False),
    sa.Column("origin_external_record_id", sa.String(length=255), nullable=True),
    sa.Column("validation_status", sa.String(length=32), nullable=True),
    sa.Column("reconciliation_status", sa.String(length=32), nullable=True),
    sa.Column("sla_coverage", postgresql.ARRAY(sa.Text()), nullable=False),
)

fact_requisitions = sa.Table(
    "fact_requisitions",
    METADATA,
    _uuid("id", primary_key=True),
    *_snapshot_columns(),
    sa.Column("period_month", sa.Date(), nullable=True),
    sa.Column("requisition_number", sa.String(length=100), nullable=True),
    _uuid("supplier_id", nullable=True),
    sa.Column("requested_on", sa.Date(), nullable=True),
    sa.Column("needed_by", sa.Date(), nullable=True),
    sa.Column("status", sa.String(length=32), nullable=True),
    sa.Column("origin_source_id", sa.String(length=100), nullable=False),
    sa.Column("reconciliation_status", sa.String(length=32), nullable=False),
    sa.Column("validation_status", sa.String(length=32), nullable=True),
)

fact_quotes = sa.Table(
    "fact_quotes",
    METADATA,
    _uuid("id", primary_key=True),
    *_snapshot_columns(),
    sa.Column("period_month", sa.Date(), nullable=True),
    sa.Column("quote_number", sa.String(length=100), nullable=True),
    _uuid("supplier_id", nullable=True),
    _uuid("requisition_id", nullable=True),
    sa.Column("quoted_on", sa.Date(), nullable=True),
    sa.Column("quoted_lead_time_days", sa.Integer(), nullable=True),
    sa.Column("amount", sa.Numeric(18, 4), nullable=True),
    sa.Column("currency", sa.String(length=3), nullable=True),
    sa.Column("quote_response_days", sa.Integer(), nullable=True),
    sa.Column("origin_source_id", sa.String(length=100), nullable=False),
    sa.Column("reconciliation_status", sa.String(length=32), nullable=False),
    sa.Column("validation_status", sa.String(length=32), nullable=True),
)

fact_purchase_orders = sa.Table(
    "fact_purchase_orders",
    METADATA,
    _uuid("id", primary_key=True),
    *_snapshot_columns(),
    sa.Column("period_month", sa.Date(), nullable=True),
    sa.Column("purchase_order_number", sa.String(length=100), nullable=True),
    _uuid("supplier_id", nullable=True),
    _uuid("requisition_id", nullable=True),
    sa.Column("ordered_on", sa.Date(), nullable=True),
    sa.Column("committed_delivery_date", sa.Date(), nullable=True),
    sa.Column("status", sa.String(length=32), nullable=True),
    sa.Column("total_amount", sa.Numeric(18, 4), nullable=True),
    sa.Column("currency", sa.String(length=3), nullable=True),
    sa.Column("is_pending", sa.Boolean(), nullable=True),
    sa.Column("is_overdue", sa.Boolean(), nullable=True),
    sa.Column("origin_source_id", sa.String(length=100), nullable=False),
    sa.Column("reconciliation_status", sa.String(length=32), nullable=False),
    sa.Column("validation_status", sa.String(length=32), nullable=True),
)

fact_deliveries = sa.Table(
    "fact_deliveries",
    METADATA,
    _uuid("id", primary_key=True),
    *_snapshot_columns(),
    sa.Column("period_month", sa.Date(), nullable=True),
    sa.Column("delivery_number", sa.String(length=100), nullable=True),
    _uuid("purchase_order_id", nullable=True),
    sa.Column("delivered_on", sa.Date(), nullable=True),
    sa.Column("is_on_time", sa.Boolean(), nullable=True),
    sa.Column("lead_time_days", sa.Integer(), nullable=True),
    sa.Column("delay_days", sa.Integer(), nullable=True),
    sa.Column("sla_status", sa.String(length=32), nullable=False),
    sa.Column("origin_source_id", sa.String(length=100), nullable=False),
    sa.Column("reconciliation_status", sa.String(length=32), nullable=False),
    sa.Column("validation_status", sa.String(length=32), nullable=True),
)

fact_quarantined_records = sa.Table(
    "fact_quarantined_records",
    METADATA,
    _uuid("source_record_id", primary_key=True),
    *_snapshot_columns(),
    sa.Column("entity_type", sa.String(length=32), nullable=False),
    sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
)

agg_operational_kpis = sa.Table(
    "agg_operational_kpis",
    METADATA,
    _uuid("id", primary_key=True),
    *_snapshot_columns(),
    *_grain_columns(),
    sa.Column("kpi_code", sa.String(length=64), nullable=False),
    sa.Column("kpi_catalog_version", sa.String(length=32), nullable=False),
    _uuid("supplier_id", nullable=True),
    sa.Column("origin_source_id", sa.String(length=100), nullable=True),
    sa.Column("supplier_name", sa.String(length=255), nullable=True),
    sa.Column("currency", sa.String(length=3), nullable=True),
    sa.Column("value", sa.Numeric(18, 4), nullable=True),
    sa.Column("numerator", sa.Numeric(18, 4), nullable=True),
    sa.Column("denominator", sa.Numeric(18, 4), nullable=True),
    _count("eligible_count"),
    _count("excluded_unmeasurable_count"),
    _count("unlinked_count"),
    _count("warning_included_count"),
    _uuid_array("evidence_entity_ids"),
    sa.Column("evidence_truncated", sa.Boolean(), nullable=False),
)

agg_supplier_performance = sa.Table(
    "agg_supplier_performance",
    METADATA,
    _uuid("id", primary_key=True),
    *_snapshot_columns(),
    *_grain_columns(),
    _uuid("supplier_id"),
    sa.Column("origin_source_id", sa.String(length=100), nullable=True),
    sa.Column("supplier_name", sa.String(length=255), nullable=True),
    sa.Column("otd_rate", sa.Numeric(18, 4), nullable=True),
    sa.Column("average_lead_time_days", sa.Numeric(18, 4), nullable=True),
    sa.Column("average_delay_days", sa.Numeric(18, 4), nullable=True),
    sa.Column("average_quote_response_days", sa.Numeric(18, 4), nullable=True),
    sa.Column("spend_by_currency", postgresql.JSONB(), nullable=False),
    _count("sla_applicable_case_count"),
    _count("sla_compliant_case_count"),
    _count("sla_breach_case_count"),
    _count("sla_unmeasurable_case_count"),
    _count("sla_not_applicable_case_count"),
    sa.Column("kpi_catalog_version", sa.String(length=32), nullable=False),
    sa.Column("sla_catalog_version", sa.String(length=64), nullable=False),
    sa.Column("sla_config_hash", sa.String(length=64), nullable=False),
)

agg_sla_compliance = sa.Table(
    "agg_sla_compliance",
    METADATA,
    _uuid("id", primary_key=True),
    *_snapshot_columns(),
    *_grain_columns(),
    _uuid("supplier_id"),
    sa.Column("origin_source_id", sa.String(length=100), nullable=True),
    sa.Column("supplier_name", sa.String(length=255), nullable=True),
    sa.Column("metric", sa.String(length=64), nullable=False),
    sa.Column("sla_id", sa.String(length=64), nullable=True),
    sa.Column("rule_scope_type", sa.String(length=16), nullable=True),
    sa.Column("target", sa.Numeric(18, 4), nullable=True),
    sa.Column("effective_from", sa.Date(), nullable=True),
    sa.Column("effective_to", sa.Date(), nullable=True),
    sa.Column("sla_status", sa.String(length=32), nullable=False),
    sa.Column("case_value", sa.Numeric(18, 4), nullable=True),
    sa.Column("numerator", sa.Numeric(18, 4), nullable=True),
    sa.Column("denominator", sa.Numeric(18, 4), nullable=True),
    _count("eligible_count"),
    _count("unmeasurable_count"),
    _count("not_applicable_count"),
    _uuid_array("evidence_entity_ids"),
    sa.Column("evidence_truncated", sa.Boolean(), nullable=False),
    sa.Column("sla_catalog_version", sa.String(length=64), nullable=False),
    sa.Column("sla_config_hash", sa.String(length=64), nullable=False),
)

agg_operational_risks = sa.Table(
    "agg_operational_risks",
    METADATA,
    _uuid("id", primary_key=True),
    *_snapshot_columns(),
    *_grain_columns(),
    _count("late_delivery_count"),
    _count("overdue_po_count"),
    _count("sla_breach_count"),
    _count("quarantined_source_record_count"),
    _count("warning_curated_row_count"),
    _count("unresolved_link_count"),
    _count("ambiguous_link_count"),
    _uuid_array("late_delivery_evidence"),
    _uuid_array("overdue_po_evidence"),
    _uuid_array("sla_breach_evidence"),
    _uuid_array("quarantined_evidence"),
    _uuid_array("warning_evidence"),
    _uuid_array("unresolved_evidence"),
    _uuid_array("ambiguous_evidence"),
    sa.Column("late_delivery_evidence_truncated", sa.Boolean(), nullable=False),
    sa.Column("overdue_po_evidence_truncated", sa.Boolean(), nullable=False),
    sa.Column("sla_breach_evidence_truncated", sa.Boolean(), nullable=False),
    sa.Column("quarantined_evidence_truncated", sa.Boolean(), nullable=False),
    sa.Column("warning_evidence_truncated", sa.Boolean(), nullable=False),
    sa.Column("unresolved_evidence_truncated", sa.Boolean(), nullable=False),
    sa.Column("ambiguous_evidence_truncated", sa.Boolean(), nullable=False),
    sa.Column("kpi_catalog_version", sa.String(length=32), nullable=False),
    sa.Column("sla_catalog_version", sa.String(length=64), nullable=False),
    sa.Column("sla_config_hash", sa.String(length=64), nullable=False),
)

# Insert order is dimension -> facts -> aggregates; deletes run in reverse.
SNAPSHOT_TABLES: tuple[sa.Table, ...] = (
    dim_suppliers,
    fact_requisitions,
    fact_quotes,
    fact_purchase_orders,
    fact_deliveries,
    fact_quarantined_records,
    agg_operational_kpis,
    agg_supplier_performance,
    agg_sla_compliance,
    agg_operational_risks,
)

__all__ = [
    "SCHEMA",
    "METADATA",
    "SNAPSHOT_TABLES",
    "refresh_runs",
    "dim_suppliers",
    "fact_requisitions",
    "fact_quotes",
    "fact_purchase_orders",
    "fact_deliveries",
    "fact_quarantined_records",
    "agg_operational_kpis",
    "agg_supplier_performance",
    "agg_sla_compliance",
    "agg_operational_risks",
]
