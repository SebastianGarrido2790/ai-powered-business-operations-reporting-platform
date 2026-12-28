"""Create the append-only report-narrative table.

Revision ID: 0012_sourcing_report_narratives
Revises: 0011_sourcing_communications
Create Date: 2026-12-28

Governed by:
- SDD 004 §3 / FR-RN-01/07: versioned narratives in a separate table;
  ``report_runs`` constraint/trigger and the 16-column ``v_report_runs``
  remain untouched; ``bopf_bi_reader`` gets no access.
- D-07: decoupled narrative persistence; deterministic reports unaffected.
- INV-015: additive, reversible migration.
"""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012_sourcing_report_narratives"
down_revision: str | None = "0011_sourcing_communications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ANALYTICS_SCHEMA: Final[str] = "analytics_sourcing"


def upgrade() -> None:
    """Create ``analytics_sourcing.report_narratives``."""
    op.create_table(
        "report_narratives",
        sa.Column(
            "narrative_id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("report_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("analytics_refresh_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "data_cutoff_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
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
        sa.Column(
            "ai_generated",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("review_status", sa.String(length=16), nullable=False),
        sa.Column("reviewed_by", sa.String(length=255), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_correlation_id", sa.String(length=100), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("revision_number >= 1", name="ck_report_narratives_revision"),
        sa.CheckConstraint(
            "anomaly_context_status IN ('included', 'unavailable')",
            name="ck_report_narratives_anomaly_status",
        ),
        sa.CheckConstraint(
            "grounding_status IN ('PASSED', 'FAILED')",
            name="ck_report_narratives_grounding_status",
        ),
        sa.CheckConstraint(
            "review_status IN ('DRAFT', 'VALIDATED', 'REJECTED')",
            name="ck_report_narratives_review_status",
        ),
        sa.CheckConstraint("ai_generated = true", name="ck_report_narratives_ai_generated"),
        sa.CheckConstraint(
            "review_status <> 'VALIDATED' OR grounding_status = 'PASSED'",
            name="ck_report_narratives_validated_requires_passed",
        ),
        sa.ForeignKeyConstraint(
            ["report_run_id"],
            ["analytics_sourcing.report_runs.id"],
            ondelete="RESTRICT",
            name="fk_report_narratives_report_run",
        ),
        sa.ForeignKeyConstraint(
            ["analytics_refresh_run_id"],
            ["analytics_sourcing.refresh_runs.refresh_run_id"],
            ondelete="RESTRICT",
            name="fk_report_narratives_refresh_run",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["platform.jobs.id"],
            ondelete="RESTRICT",
            name="fk_report_narratives_job",
        ),
        sa.ForeignKeyConstraint(
            ["llm_execution_id"],
            ["platform.llm_executions.execution_id"],
            ondelete="RESTRICT",
            name="fk_report_narratives_llm_execution",
        ),
        sa.PrimaryKeyConstraint("narrative_id", name="pk_report_narratives"),
        sa.UniqueConstraint(
            "report_run_id", "revision_number", name="uq_report_narratives_report_revision"
        ),
        sa.UniqueConstraint(
            "submitted_by", "idempotency_key", name="uq_report_narratives_submitter_key"
        ),
        schema=_ANALYTICS_SCHEMA,
    )
    op.create_index(
        "ix_report_narratives_report_run",
        "report_narratives",
        ["report_run_id"],
        schema=_ANALYTICS_SCHEMA,
    )
    # No grants for bopf_bi_reader: raw tables are never exposed to BI (FR-RN-01).


def downgrade() -> None:
    """Drop only ``analytics_sourcing.report_narratives``."""
    op.drop_index(
        "ix_report_narratives_report_run",
        table_name="report_narratives",
        schema=_ANALYTICS_SCHEMA,
    )
    op.drop_table("report_narratives", schema=_ANALYTICS_SCHEMA)
