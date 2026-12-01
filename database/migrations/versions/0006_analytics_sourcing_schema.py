"""Create the analytics_sourcing read models, views, and BI reader grants.

Revision ID: 0006_analytics_sourcing_schema
Revises: 0005_sourcing_analytics_attributes
Create Date: 2026-11-29

Governed by:
- M3-D04: analytical read models with one cutoff and one refresh run per snapshot.
- M3-D04.1: full rebuild through DELETE + INSERT under MVCC.
- M3-D04.2: cluster-scoped NOLOGIN group role with view-only SELECT grants.
- ADR-010: BI reads stable contract views, never curated or platform state.
- INV-015: hand-written, versioned migration; no startup DDL.

Contract: reports/docs/phases/m3/003-analytics-read-models-and-refresh/spec.md
sections 4-6. Views use explicit column lists so a later column addition cannot
silently change a BI contract.
"""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_analytics_sourcing_schema"
down_revision: str | None = "0005_sourcing_analytics_attributes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "analytics_sourcing"
_ROLE = "bopf_bi_reader"
_ZERO_UUID = "'00000000-0000-0000-0000-000000000000'::uuid"

SNAPSHOT_TABLES: Final[tuple[str, ...]] = (
    "agg_operational_risks",
    "agg_sla_compliance",
    "agg_supplier_performance",
    "agg_operational_kpis",
    "fact_deliveries",
    "fact_purchase_orders",
    "fact_quotes",
    "fact_requisitions",
    "dim_suppliers",
)

VIEWS: Final[tuple[str, ...]] = (
    "v_dim_suppliers",
    "v_fact_requisitions",
    "v_fact_quotes",
    "v_fact_purchase_orders",
    "v_fact_deliveries",
    "v_operational_kpis",
    "v_supplier_performance",
    "v_sla_compliance",
    "v_operational_risks",
    "v_data_freshness",
)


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
    """Return the lineage columns shared by every snapshot row."""
    return [
        _uuid("refresh_run_id"),
        sa.Column("data_cutoff_at", sa.DateTime(timezone=True), nullable=False),
    ]


def _grain_columns() -> list[sa.Column[object]]:
    """Return the aggregate period grain columns."""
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


def _period_check(table: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(
        "period_kind IN ('MONTH', 'CUMULATIVE')",
        name=f"ck_{table}_period_kind",
    )


def _non_negative(table: str, columns: Sequence[str]) -> sa.CheckConstraint:
    expression = " AND ".join(f"{column} >= 0" for column in columns)
    return sa.CheckConstraint(expression, name=f"ck_{table}_non_negative_counts")


def upgrade() -> None:
    """Create the analytics schema, tables, views, and BI grants."""
    op.execute(f"CREATE SCHEMA IF NOT EXISTS {_SCHEMA}")

    op.create_table(
        "refresh_runs",
        sa.Column(
            "refresh_run_id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("data_cutoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_ingestion_watermark", sa.DateTime(timezone=True), nullable=True),
        sa.Column("kpi_catalog_version", sa.String(length=32), nullable=False),
        sa.Column("sla_catalog_version", sa.String(length=64), nullable=False),
        sa.Column("sla_config_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("row_counts", postgresql.JSONB(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("refresh_run_id", name="pk_refresh_runs"),
        sa.UniqueConstraint("job_id", name="uq_refresh_runs_job_id"),
        sa.CheckConstraint(
            "status IN ('RUNNING', 'SUCCEEDED', 'FAILED', 'ABANDONED')",
            name="ck_refresh_runs_status",
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_refresh_runs_duration_ms",
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_refresh_runs_status_started",
        "refresh_runs",
        ["status", "started_at"],
        schema=_SCHEMA,
    )

    op.create_table(
        "dim_suppliers",
        _uuid("id", primary_key=True),
        *_snapshot_columns(),
        sa.Column("name", sa.String(length=255), nullable=True),
        sa.Column("country", sa.String(length=3), nullable=True),
        sa.Column("category", sa.String(length=100), nullable=True),
        sa.Column("origin_source_id", sa.String(length=100), nullable=False),
        sa.Column("origin_external_record_id", sa.String(length=255), nullable=True),
        sa.Column(
            "sla_coverage",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dim_suppliers"),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_dim_suppliers_refresh_run", "dim_suppliers", ["refresh_run_id"], schema=_SCHEMA
    )

    op.create_table(
        "fact_requisitions",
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
        sa.PrimaryKeyConstraint("id", name="pk_fact_requisitions"),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_fact_requisitions_period_month", "fact_requisitions", ["period_month"], schema=_SCHEMA
    )
    op.create_index(
        "ix_fact_requisitions_supplier", "fact_requisitions", ["supplier_id"], schema=_SCHEMA
    )
    op.create_index(
        "ix_fact_requisitions_refresh_run", "fact_requisitions", ["refresh_run_id"], schema=_SCHEMA
    )

    op.create_table(
        "fact_quotes",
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
        sa.PrimaryKeyConstraint("id", name="pk_fact_quotes"),
        schema=_SCHEMA,
    )
    op.create_index("ix_fact_quotes_period_month", "fact_quotes", ["period_month"], schema=_SCHEMA)
    op.create_index("ix_fact_quotes_supplier", "fact_quotes", ["supplier_id"], schema=_SCHEMA)
    op.create_index("ix_fact_quotes_refresh_run", "fact_quotes", ["refresh_run_id"], schema=_SCHEMA)

    op.create_table(
        "fact_purchase_orders",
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
        sa.PrimaryKeyConstraint("id", name="pk_fact_purchase_orders"),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_fact_purchase_orders_period_month",
        "fact_purchase_orders",
        ["period_month"],
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_fact_purchase_orders_supplier",
        "fact_purchase_orders",
        ["supplier_id"],
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_fact_purchase_orders_refresh_run",
        "fact_purchase_orders",
        ["refresh_run_id"],
        schema=_SCHEMA,
    )

    op.create_table(
        "fact_deliveries",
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
        sa.PrimaryKeyConstraint("id", name="pk_fact_deliveries"),
        sa.CheckConstraint(
            "sla_status IN ('COMPLIANT', 'BREACH', 'NOT_APPLICABLE', 'UNMEASURABLE')",
            name="ck_fact_deliveries_sla_status",
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_fact_deliveries_period_month", "fact_deliveries", ["period_month"], schema=_SCHEMA
    )
    op.create_index(
        "ix_fact_deliveries_purchase_order",
        "fact_deliveries",
        ["purchase_order_id"],
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_fact_deliveries_refresh_run", "fact_deliveries", ["refresh_run_id"], schema=_SCHEMA
    )

    op.create_table(
        "agg_operational_kpis",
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
        sa.Column(
            "evidence_truncated", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.PrimaryKeyConstraint("id", name="pk_agg_operational_kpis"),
        _period_check("agg_operational_kpis"),
        _non_negative(
            "agg_operational_kpis",
            (
                "eligible_count",
                "excluded_unmeasurable_count",
                "unlinked_count",
                "warning_included_count",
            ),
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_agg_operational_kpis_refresh_run",
        "agg_operational_kpis",
        ["refresh_run_id"],
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_agg_operational_kpis_period",
        "agg_operational_kpis",
        ["period_kind", "period_start"],
        schema=_SCHEMA,
    )

    op.create_table(
        "agg_supplier_performance",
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
        sa.Column(
            "spend_by_currency",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        _count("sla_applicable_case_count"),
        _count("sla_compliant_case_count"),
        _count("sla_breach_case_count"),
        _count("sla_unmeasurable_case_count"),
        _count("sla_not_applicable_case_count"),
        sa.Column("kpi_catalog_version", sa.String(length=32), nullable=False),
        sa.Column("sla_catalog_version", sa.String(length=64), nullable=False),
        sa.Column("sla_config_hash", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_agg_supplier_performance"),
        _period_check("agg_supplier_performance"),
        _non_negative(
            "agg_supplier_performance",
            (
                "sla_applicable_case_count",
                "sla_compliant_case_count",
                "sla_breach_case_count",
                "sla_unmeasurable_case_count",
                "sla_not_applicable_case_count",
            ),
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_agg_supplier_performance_refresh_run",
        "agg_supplier_performance",
        ["refresh_run_id"],
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_agg_supplier_performance_period",
        "agg_supplier_performance",
        ["period_kind", "period_start"],
        schema=_SCHEMA,
    )

    op.create_table(
        "agg_sla_compliance",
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
        sa.Column(
            "evidence_truncated", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("sla_catalog_version", sa.String(length=64), nullable=False),
        sa.Column("sla_config_hash", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_agg_sla_compliance"),
        _period_check("agg_sla_compliance"),
        sa.CheckConstraint(
            "sla_status IN ('COMPLIANT', 'BREACH', 'NOT_APPLICABLE', 'UNMEASURABLE')",
            name="ck_agg_sla_compliance_sla_status",
        ),
        _non_negative(
            "agg_sla_compliance",
            ("eligible_count", "unmeasurable_count", "not_applicable_count"),
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_agg_sla_compliance_refresh_run",
        "agg_sla_compliance",
        ["refresh_run_id"],
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_agg_sla_compliance_period",
        "agg_sla_compliance",
        ["period_kind", "period_start"],
        schema=_SCHEMA,
    )

    op.create_table(
        "agg_operational_risks",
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
        sa.Column(
            "late_delivery_evidence_truncated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "overdue_po_evidence_truncated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "sla_breach_evidence_truncated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "quarantined_evidence_truncated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "warning_evidence_truncated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "unresolved_evidence_truncated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "ambiguous_evidence_truncated",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("kpi_catalog_version", sa.String(length=32), nullable=False),
        sa.Column("sla_catalog_version", sa.String(length=64), nullable=False),
        sa.Column("sla_config_hash", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_agg_operational_risks"),
        _period_check("agg_operational_risks"),
        _non_negative(
            "agg_operational_risks",
            (
                "late_delivery_count",
                "overdue_po_count",
                "sla_breach_count",
                "quarantined_source_record_count",
                "warning_curated_row_count",
                "unresolved_link_count",
                "ambiguous_link_count",
            ),
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_agg_operational_risks_refresh_run",
        "agg_operational_risks",
        ["refresh_run_id"],
        schema=_SCHEMA,
    )

    # Expression unique indexes over the aggregate grain. Global and
    # non-monetary rows carry nulls, so the key coalesces them to fixed values.
    op.execute(
        f"CREATE UNIQUE INDEX uq_agg_operational_kpis_grain ON {_SCHEMA}.agg_operational_kpis "
        "(period_kind, period_start, period_end, kpi_code, "
        f"COALESCE(supplier_id, {_ZERO_UUID}), COALESCE(currency, ''))"
    )
    op.execute(
        f"CREATE UNIQUE INDEX uq_agg_supplier_performance_grain ON "
        f"{_SCHEMA}.agg_supplier_performance "
        "(period_kind, period_start, period_end, "
        f"COALESCE(supplier_id, {_ZERO_UUID}))"
    )
    op.execute(
        f"CREATE UNIQUE INDEX uq_agg_sla_compliance_grain ON {_SCHEMA}.agg_sla_compliance "
        "(period_kind, period_start, period_end, supplier_id, metric)"
    )
    op.execute(
        f"CREATE UNIQUE INDEX uq_agg_operational_risks_run ON {_SCHEMA}.agg_operational_risks "
        "(refresh_run_id)"
    )

    _create_views()
    _apply_grants()


def _create_views() -> None:
    """Create the explicit-column BI contract views."""
    definitions = {
        "v_dim_suppliers": (
            "SELECT id, refresh_run_id, data_cutoff_at, name, country, category, "
            "origin_source_id, origin_external_record_id, sla_coverage "
            f"FROM {_SCHEMA}.dim_suppliers"
        ),
        "v_fact_requisitions": (
            "SELECT id, refresh_run_id, data_cutoff_at, period_month, requisition_number, "
            "supplier_id, requested_on, needed_by, status, origin_source_id, "
            "reconciliation_status "
            f"FROM {_SCHEMA}.fact_requisitions"
        ),
        "v_fact_quotes": (
            "SELECT id, refresh_run_id, data_cutoff_at, period_month, quote_number, "
            "supplier_id, requisition_id, quoted_on, quoted_lead_time_days, amount, "
            "currency, quote_response_days, origin_source_id, reconciliation_status "
            f"FROM {_SCHEMA}.fact_quotes"
        ),
        "v_fact_purchase_orders": (
            "SELECT id, refresh_run_id, data_cutoff_at, period_month, "
            "purchase_order_number, supplier_id, requisition_id, ordered_on, "
            "committed_delivery_date, status, total_amount, currency, is_pending, "
            "is_overdue, origin_source_id, reconciliation_status "
            f"FROM {_SCHEMA}.fact_purchase_orders"
        ),
        "v_fact_deliveries": (
            "SELECT id, refresh_run_id, data_cutoff_at, period_month, delivery_number, "
            "purchase_order_id, delivered_on, is_on_time, lead_time_days, delay_days, "
            "sla_status, origin_source_id, reconciliation_status "
            f"FROM {_SCHEMA}.fact_deliveries"
        ),
        "v_operational_kpis": (
            "SELECT a.refresh_run_id, a.data_cutoff_at, a.period_kind, a.period_start, "
            "a.period_end, a.kpi_code, a.kpi_catalog_version, a.supplier_id, "
            "a.origin_source_id, a.supplier_name, d.country, d.category, a.currency, "
            "a.value, a.numerator, a.denominator, a.eligible_count, "
            "a.excluded_unmeasurable_count, a.unlinked_count, "
            "a.warning_included_count, a.evidence_entity_ids, a.evidence_truncated "
            f"FROM {_SCHEMA}.agg_operational_kpis a "
            f"LEFT JOIN {_SCHEMA}.dim_suppliers d "
            "ON d.id = a.supplier_id AND d.refresh_run_id = a.refresh_run_id"
        ),
        "v_supplier_performance": (
            "SELECT id, refresh_run_id, data_cutoff_at, period_kind, period_start, "
            "period_end, supplier_id, origin_source_id, supplier_name, otd_rate, "
            "average_lead_time_days, average_delay_days, average_quote_response_days, "
            "spend_by_currency, sla_applicable_case_count, sla_compliant_case_count, "
            "sla_breach_case_count, sla_unmeasurable_case_count, "
            "sla_not_applicable_case_count, kpi_catalog_version, sla_catalog_version, "
            "sla_config_hash "
            f"FROM {_SCHEMA}.agg_supplier_performance"
        ),
        "v_sla_compliance": (
            "SELECT id, refresh_run_id, data_cutoff_at, period_kind, period_start, "
            "period_end, supplier_id, origin_source_id, supplier_name, metric, sla_id, "
            "rule_scope_type, target, effective_from, effective_to, sla_status, "
            "case_value, numerator, denominator, eligible_count, unmeasurable_count, "
            "not_applicable_count, evidence_entity_ids, evidence_truncated, "
            "sla_catalog_version, sla_config_hash "
            f"FROM {_SCHEMA}.agg_sla_compliance"
        ),
        "v_operational_risks": (
            "SELECT id, refresh_run_id, data_cutoff_at, period_kind, period_start, "
            "period_end, late_delivery_count, overdue_po_count, sla_breach_count, "
            "quarantined_source_record_count, warning_curated_row_count, "
            "unresolved_link_count, ambiguous_link_count, late_delivery_evidence, "
            "overdue_po_evidence, sla_breach_evidence, quarantined_evidence, "
            "warning_evidence, unresolved_evidence, ambiguous_evidence, "
            "late_delivery_evidence_truncated, overdue_po_evidence_truncated, "
            "sla_breach_evidence_truncated, quarantined_evidence_truncated, "
            "warning_evidence_truncated, unresolved_evidence_truncated, "
            "ambiguous_evidence_truncated, kpi_catalog_version, sla_catalog_version, "
            "sla_config_hash "
            f"FROM {_SCHEMA}.agg_operational_risks"
        ),
        "v_data_freshness": (
            "SELECT refresh_run_id, job_id, data_cutoff_at, source_ingestion_watermark, "
            "kpi_catalog_version, sla_catalog_version, sla_config_hash, started_at, "
            "completed_at, duration_ms, row_counts "
            f"FROM {_SCHEMA}.refresh_runs WHERE status = 'SUCCEEDED' "
            "ORDER BY completed_at DESC LIMIT 1"
        ),
    }
    for name, definition in definitions.items():
        op.execute(f"CREATE VIEW {_SCHEMA}.{name} AS {definition}")


def _apply_grants() -> None:
    """Ensure the NOLOGIN group role and grant view-only SELECT."""
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{_ROLE}') THEN
                EXECUTE 'CREATE ROLE {_ROLE} NOLOGIN';
            END IF;
        END
        $$;
        """
    )
    op.execute(f"ALTER ROLE {_ROLE} NOLOGIN")

    # Revoke anything the role may have inherited or been granted previously.
    op.execute(f"REVOKE ALL ON SCHEMA {_SCHEMA} FROM {_ROLE}")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA {_SCHEMA} FROM {_ROLE}")
    op.execute(f"REVOKE ALL ON SCHEMA sourcing FROM {_ROLE}")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA sourcing FROM {_ROLE}")
    op.execute(f"REVOKE ALL ON SCHEMA platform FROM {_ROLE}")
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA platform FROM {_ROLE}")
    op.execute(f"REVOKE ALL ON SCHEMA public FROM {_ROLE}")

    op.execute(f"GRANT USAGE ON SCHEMA {_SCHEMA} TO {_ROLE}")
    for view in VIEWS:
        op.execute(f"GRANT SELECT ON {_SCHEMA}.{view} TO {_ROLE}")


def downgrade() -> None:
    """Revoke grants and remove the schema; the cluster role is preserved."""
    op.execute(f"REVOKE ALL ON SCHEMA {_SCHEMA} FROM {_ROLE}")
    for view in VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {_SCHEMA}.{view}")
    for table in SNAPSHOT_TABLES:
        op.drop_table(table, schema=_SCHEMA)
    op.drop_table("refresh_runs", schema=_SCHEMA)
    op.execute(f"DROP SCHEMA IF EXISTS {_SCHEMA}")
