"""Add Sourcing report runs and complete report-generation inputs.

Revision ID: 0007_sourcing_reports
Revises: 0006_analytics_sourcing_schema
Create Date: 2026-12-02

Governed by:
- SDD 004: immutable report snapshots, versioned submissions, and publication lifecycle.
- SDD 004 amendment approved 2026-12-02: snapshot source validation statuses and
  quarantined records so custom-period reports use cutoff-consistent inputs.
- INV-006 / INV-008 / INV-012: authoritative persistence, worker execution, and
  human validation for executive publication.
- INV-015: explicit reversible migration; no startup DDL.
"""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_sourcing_reports"
down_revision: str | None = "0006_analytics_sourcing_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA: Final[str] = "analytics_sourcing"
_ROLE: Final[str] = "bopf_bi_reader"
_REPORT_TYPES: Final[str] = (
    "'daily_operational_digest', 'weekly_supplier_performance', "
    "'monthly_executive_summary', 'on_demand'"
)
_VALIDATION_STATUSES: Final[str] = "'VALID', 'WARNING', 'QUARANTINED'"


def upgrade() -> None:
    """Add report persistence and the source fields needed for deterministic evaluation."""
    op.add_column(
        "refresh_runs",
        sa.Column(
            "reporting_inputs_complete",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        schema=_SCHEMA,
    )

    for table in (
        "dim_suppliers",
        "fact_requisitions",
        "fact_quotes",
        "fact_purchase_orders",
        "fact_deliveries",
    ):
        op.add_column(
            table,
            sa.Column("validation_status", sa.String(length=32), nullable=True),
            schema=_SCHEMA,
        )
        op.create_check_constraint(
            f"ck_{table}_validation_status",
            table,
            f"validation_status IS NULL OR validation_status IN ({_VALIDATION_STATUSES})",
            schema=_SCHEMA,
        )
    op.add_column(
        "dim_suppliers",
        sa.Column("reconciliation_status", sa.String(length=32), nullable=True),
        schema=_SCHEMA,
    )
    op.create_check_constraint(
        "ck_dim_suppliers_reconciliation_status",
        "dim_suppliers",
        "reconciliation_status IS NULL OR reconciliation_status IN "
        "('UNRESOLVED', 'AMBIGUOUS', 'CONFIRMED')",
        schema=_SCHEMA,
    )

    op.create_table(
        "fact_quarantined_records",
        sa.Column("source_record_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("refresh_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("data_cutoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("source_record_id", name="pk_fact_quarantined_records"),
        sa.CheckConstraint(
            "entity_type IN ('supplier', 'requisition', 'quote', 'purchase_order', 'delivery')",
            name="ck_fact_quarantined_records_entity_type",
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_fact_quarantined_records_refresh_run",
        "fact_quarantined_records",
        ["refresh_run_id"],
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_fact_quarantined_records_received_at",
        "fact_quarantined_records",
        ["received_at"],
        schema=_SCHEMA,
    )
    op.execute(f"REVOKE ALL ON {_SCHEMA}.fact_quarantined_records FROM {_ROLE}, PUBLIC")

    _replace_fact_views(include_validation_status=True)
    _create_report_runs()
    _create_immutability_trigger()
    _create_report_view()
    op.execute(f"REVOKE ALL ON {_SCHEMA}.report_runs FROM {_ROLE}, PUBLIC")
    op.execute(f"GRANT SELECT ON {_SCHEMA}.v_dim_suppliers TO {_ROLE}")
    for view in (
        "v_fact_requisitions",
        "v_fact_quotes",
        "v_fact_purchase_orders",
        "v_fact_deliveries",
        "v_report_runs",
    ):
        op.execute(f"GRANT SELECT ON {_SCHEMA}.{view} TO {_ROLE}")


def _replace_fact_views(*, include_validation_status: bool) -> None:
    """Recreate affected views with their explicit Stage 3 columns and optional status tail."""
    definitions: dict[str, tuple[str, str]] = {
        "v_dim_suppliers": (
            "id, refresh_run_id, data_cutoff_at, name, country, category, "
            "origin_source_id, origin_external_record_id, sla_coverage",
            "dim_suppliers",
        ),
        "v_fact_requisitions": (
            "id, refresh_run_id, data_cutoff_at, period_month, requisition_number, "
            "supplier_id, requested_on, needed_by, status, origin_source_id, "
            "reconciliation_status",
            "fact_requisitions",
        ),
        "v_fact_quotes": (
            "id, refresh_run_id, data_cutoff_at, period_month, quote_number, supplier_id, "
            "requisition_id, quoted_on, quoted_lead_time_days, amount, currency, "
            "quote_response_days, origin_source_id, reconciliation_status",
            "fact_quotes",
        ),
        "v_fact_purchase_orders": (
            "id, refresh_run_id, data_cutoff_at, period_month, purchase_order_number, "
            "supplier_id, requisition_id, ordered_on, committed_delivery_date, status, "
            "total_amount, currency, is_pending, is_overdue, origin_source_id, "
            "reconciliation_status",
            "fact_purchase_orders",
        ),
        "v_fact_deliveries": (
            "id, refresh_run_id, data_cutoff_at, period_month, delivery_number, "
            "purchase_order_id, delivered_on, is_on_time, lead_time_days, delay_days, "
            "sla_status, origin_source_id, reconciliation_status",
            "fact_deliveries",
        ),
    }
    for view, (columns, table) in definitions.items():
        op.execute(f"DROP VIEW {_SCHEMA}.{view}")
        status_columns = ""
        if include_validation_status:
            status_columns = (
                ", validation_status, reconciliation_status"
                if table == "dim_suppliers"
                else ", validation_status"
            )
        op.execute(
            f"CREATE VIEW {_SCHEMA}.{view} AS SELECT {columns}{status_columns} "
            f"FROM {_SCHEMA}.{table}"
        )


def _create_report_runs() -> None:
    op.create_table(
        "report_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("report_type", sa.String(length=64), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("data_cutoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("analytics_refresh_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("submitted_by", sa.String(length=255), nullable=False),
        sa.Column("correlation_id", sa.String(length=100), nullable=True),
        sa.Column("kpi_catalog_version", sa.String(length=32), nullable=False),
        sa.Column("sla_catalog_version", sa.String(length=64), nullable=True),
        sa.Column("kpi_snapshot", postgresql.JSONB(), nullable=True),
        sa.Column("risk_summary", postgresql.JSONB(), nullable=True),
        sa.Column("evidence_refs", postgresql.JSONB(), nullable=True),
        sa.Column("narrative", postgresql.JSONB(), nullable=True),
        sa.Column("generation_status", sa.String(length=32), nullable=False),
        sa.Column(
            "publication_status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'DRAFT'"),
        ),
        sa.Column("validated_by", sa.String(length=255), nullable=True),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("validation_notes", sa.Text(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_report_runs"),
        sa.UniqueConstraint("job_id", name="uq_report_runs_job_id"),
        sa.UniqueConstraint(
            "submitted_by",
            "idempotency_key",
            name="uq_report_runs_submitter_idempotency",
        ),
        sa.UniqueConstraint(
            "report_type",
            "period_start",
            "period_end",
            "revision_number",
            name="uq_report_runs_period_revision",
        ),
        sa.ForeignKeyConstraint(
            ["analytics_refresh_run_id"],
            [f"{_SCHEMA}.refresh_runs.refresh_run_id"],
            name="fk_report_runs_refresh_run",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            f"report_type IN ({_REPORT_TYPES})",
            name="ck_report_runs_type",
        ),
        sa.CheckConstraint(
            "generation_status IN ('RUNNING', 'COMPLETED', 'FAILED')",
            name="ck_report_runs_gen_status",
        ),
        sa.CheckConstraint(
            "publication_status IN ('DRAFT', 'VALIDATED', 'PUBLISHED')",
            name="ck_report_runs_pub_status",
        ),
        sa.CheckConstraint("revision_number >= 1", name="ck_report_runs_revision"),
        sa.CheckConstraint("period_end >= period_start", name="ck_report_runs_period"),
        sa.CheckConstraint(
            "report_type = 'on_demand' OR supplier_id IS NULL",
            name="ck_report_runs_supplier_scope",
        ),
        sa.CheckConstraint(
            "duration_ms IS NULL OR duration_ms >= 0",
            name="ck_report_runs_duration",
        ),
        sa.CheckConstraint(
            "(validated_by IS NULL) = (validated_at IS NULL)",
            name="ck_report_runs_validation_metadata_pair",
        ),
        sa.CheckConstraint(
            "publication_status <> 'VALIDATED' OR "
            "(report_type = 'monthly_executive_summary' AND generation_status = 'COMPLETED' "
            "AND validated_by IS NOT NULL AND validated_at IS NOT NULL)",
            name="ck_report_runs_validated_executive",
        ),
        sa.CheckConstraint(
            "report_type <> 'monthly_executive_summary' OR publication_status = 'DRAFT' OR "
            "(generation_status = 'COMPLETED' AND validated_by IS NOT NULL "
            "AND validated_at IS NOT NULL)",
            name="ck_report_runs_executive_publication",
        ),
        sa.CheckConstraint("narrative IS NULL", name="ck_report_runs_narrative_null"),
        sa.CheckConstraint(
            "generation_status <> 'COMPLETED' OR "
            "(kpi_snapshot IS NOT NULL AND risk_summary IS NOT NULL AND evidence_refs IS NOT NULL)",
            name="ck_report_runs_completed_payload",
        ),
        sa.CheckConstraint(
            "generation_status <> 'RUNNING' OR completed_at IS NULL",
            name="ck_report_runs_running_not_completed",
        ),
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_report_runs_period",
        "report_runs",
        ["report_type", "period_start", "period_end"],
        schema=_SCHEMA,
    )
    op.create_index(
        "ix_report_runs_publication_status",
        "report_runs",
        ["publication_status"],
        schema=_SCHEMA,
    )


def _create_immutability_trigger() -> None:
    op.execute(
        f"""
        CREATE FUNCTION {_SCHEMA}.protect_completed_report_snapshot()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.generation_status IN ('COMPLETED', 'FAILED') THEN
                IF NEW.generation_status IS DISTINCT FROM OLD.generation_status
                    OR NEW.report_type IS DISTINCT FROM OLD.report_type
                    OR NEW.period_start IS DISTINCT FROM OLD.period_start
                    OR NEW.period_end IS DISTINCT FROM OLD.period_end
                    OR NEW.supplier_id IS DISTINCT FROM OLD.supplier_id
                    OR NEW.data_cutoff_at IS DISTINCT FROM OLD.data_cutoff_at
                    OR NEW.analytics_refresh_run_id IS DISTINCT FROM OLD.analytics_refresh_run_id
                    OR NEW.revision_number IS DISTINCT FROM OLD.revision_number
                    OR NEW.kpi_catalog_version IS DISTINCT FROM OLD.kpi_catalog_version
                    OR NEW.sla_catalog_version IS DISTINCT FROM OLD.sla_catalog_version
                    OR NEW.kpi_snapshot IS DISTINCT FROM OLD.kpi_snapshot
                    OR NEW.risk_summary IS DISTINCT FROM OLD.risk_summary
                    OR NEW.evidence_refs IS DISTINCT FROM OLD.evidence_refs
                    OR NEW.narrative IS DISTINCT FROM OLD.narrative THEN
                    RAISE EXCEPTION 'terminal report snapshot is immutable'
                        USING ERRCODE = 'check_violation';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER trg_report_runs_snapshot_immutable
        BEFORE UPDATE ON {_SCHEMA}.report_runs
        FOR EACH ROW EXECUTE FUNCTION {_SCHEMA}.protect_completed_report_snapshot();
        """
    )


def _create_report_view() -> None:
    """Expose completed, non-draft reports to read-only BI consumers."""
    op.execute(
        f"""
        CREATE VIEW {_SCHEMA}.v_report_runs AS
        SELECT id, report_type, period_start, period_end, supplier_id, data_cutoff_at,
               analytics_refresh_run_id, revision_number, kpi_catalog_version,
               sla_catalog_version, kpi_snapshot, risk_summary, evidence_refs,
               publication_status, validated_at, completed_at
        FROM {_SCHEMA}.report_runs
        WHERE generation_status = 'COMPLETED' AND publication_status <> 'DRAFT'
        """
    )


def downgrade() -> None:
    """Remove report storage and restore the original Stage 3 contract."""
    op.execute(f"DROP VIEW IF EXISTS {_SCHEMA}.v_report_runs")
    op.execute(
        f"DROP TRIGGER IF EXISTS trg_report_runs_snapshot_immutable ON {_SCHEMA}.report_runs"
    )
    op.execute(f"DROP FUNCTION IF EXISTS {_SCHEMA}.protect_completed_report_snapshot()")
    op.drop_index("ix_report_runs_publication_status", table_name="report_runs", schema=_SCHEMA)
    op.drop_index("ix_report_runs_period", table_name="report_runs", schema=_SCHEMA)
    op.drop_table("report_runs", schema=_SCHEMA)

    op.drop_index(
        "ix_fact_quarantined_records_received_at",
        table_name="fact_quarantined_records",
        schema=_SCHEMA,
    )
    op.drop_index(
        "ix_fact_quarantined_records_refresh_run",
        table_name="fact_quarantined_records",
        schema=_SCHEMA,
    )
    op.drop_table("fact_quarantined_records", schema=_SCHEMA)

    _replace_fact_views(include_validation_status=False)
    op.execute(
        f"ALTER TABLE {_SCHEMA}.dim_suppliers "
        "DROP CONSTRAINT IF EXISTS ck_dim_suppliers_reconciliation_status"
    )
    op.execute(f"ALTER TABLE {_SCHEMA}.dim_suppliers DROP COLUMN IF EXISTS reconciliation_status")
    for table in (
        "dim_suppliers",
        "fact_requisitions",
        "fact_quotes",
        "fact_purchase_orders",
        "fact_deliveries",
    ):
        op.drop_constraint(f"ck_{table}_validation_status", table, schema=_SCHEMA)
        op.drop_column(table, "validation_status", schema=_SCHEMA)
    op.drop_column("refresh_runs", "reporting_inputs_complete", schema=_SCHEMA)

    for view in (
        "v_dim_suppliers",
        "v_fact_requisitions",
        "v_fact_quotes",
        "v_fact_purchase_orders",
        "v_fact_deliveries",
    ):
        op.execute(f"GRANT SELECT ON {_SCHEMA}.{view} TO {_ROLE}")
