"""SQLAlchemy Core mirror for migration `0007_sourcing_reports`."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.modules.sourcing.analytics.tables import METADATA, refresh_runs

report_runs = sa.Table(
    "report_runs",
    METADATA,
    sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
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
    sa.Column("validation_correlation_id", sa.String(length=100), nullable=True),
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
    sa.ForeignKeyConstraint(
        ["analytics_refresh_run_id"],
        [refresh_runs.c.refresh_run_id],
        name="fk_report_runs_refresh_run",
        ondelete="RESTRICT",
    ),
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
    sa.CheckConstraint(
        "report_type IN ('daily_operational_digest', 'weekly_supplier_performance', "
        "'monthly_executive_summary', 'on_demand')",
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
    schema="analytics_sourcing",
)

__all__ = ["report_runs"]
