"""SQLAlchemy Core mirror for ``analytics_sourcing.report_narratives`` (0012)."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from app.modules.sourcing.analytics.tables import METADATA, refresh_runs
from app.modules.sourcing.reporting.tables import report_runs

report_narratives = sa.Table(
    "report_narratives",
    METADATA,
    sa.Column(
        "narrative_id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    ),
    sa.Column("report_run_id", postgresql.UUID(as_uuid=True), nullable=False),
    sa.Column("analytics_refresh_run_id", postgresql.UUID(as_uuid=True), nullable=False),
    sa.Column("data_cutoff_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
    sa.Column("llm_execution_id", postgresql.UUID(as_uuid=True), nullable=True),
    sa.Column("correlation_id", sa.String(length=100), nullable=True),
    sa.Column("revision_number", sa.Integer(), nullable=False),
    sa.Column("idempotency_key", sa.String(length=255), nullable=False),
    sa.Column("submitted_by", sa.String(length=255), nullable=False),
    sa.Column("prompt_version", sa.String(length=64), nullable=False),
    sa.Column("schema_version", sa.String(length=64), nullable=False),
    sa.Column("model_id", sa.String(length=128), nullable=False),
    sa.Column("fact_sheet_hash", sa.String(length=71), nullable=False),
    sa.Column("anomaly_context_status", sa.String(length=16), nullable=False),
    sa.Column("sections", postgresql.JSONB(), nullable=False),
    sa.Column("cited_facts", postgresql.JSONB(), nullable=False),
    sa.Column("grounding_status", sa.String(length=16), nullable=False),
    sa.Column("grounding_errors", postgresql.JSONB(), nullable=False),
    sa.Column("ai_generated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    sa.Column("review_status", sa.String(length=16), nullable=False),
    sa.Column("reviewed_by", sa.String(length=255), nullable=True),
    sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("review_correlation_id", sa.String(length=100), nullable=True),
    sa.Column("review_notes", sa.Text(), nullable=True),
    sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
    sa.ForeignKeyConstraint(
        ["report_run_id"],
        [report_runs.c.id],
        name="fk_report_narratives_report_run",
        ondelete="RESTRICT",
    ),
    sa.ForeignKeyConstraint(
        ["analytics_refresh_run_id"],
        [refresh_runs.c.refresh_run_id],
        name="fk_report_narratives_refresh_run",
        ondelete="RESTRICT",
    ),
    sa.UniqueConstraint(
        "report_run_id", "revision_number", name="uq_report_narratives_report_revision"
    ),
    sa.UniqueConstraint(
        "submitted_by", "idempotency_key", name="uq_report_narratives_submitter_key"
    ),
    sa.CheckConstraint(
        "review_status <> 'VALIDATED' OR grounding_status = 'PASSED'",
        name="ck_report_narratives_validated_requires_passed",
    ),
    sa.CheckConstraint("ai_generated = true", name="ck_report_narratives_ai_generated"),
    sa.Index("ix_report_narratives_report_run", "report_run_id"),
    schema="analytics_sourcing",
)

__all__ = ["report_narratives"]
