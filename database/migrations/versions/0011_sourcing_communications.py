"""Create immutable supplier-message and AI-assessment tables.

Revision ID: 0011_sourcing_communications
Revises: 0010_platform_llm_executions
Create Date: 2026-12-26

Governed by:
- SDD 003 §3 / FR-CI-01/07: immutable raw messages, append-only versioned
  assessments, idempotent ingestion, zero M6 exception-workflow columns.
- D-05/D-05.1: dedicated Sourcing tables; no curated ERP mutation.
- ADR-003: PostgreSQL is the authoritative structured store (sourcing schema).
- INV-015: additive, reversible migration; no existing object changes.
"""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_sourcing_communications"
down_revision: str | None = "0010_platform_llm_executions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SOURCING_SCHEMA: Final[str] = "sourcing"

_INTENTS_SQL = (
    "intent IN ('delivery_delay', 'delivery_confirmation', 'shipment_update', "
    "'price_change_or_quotation', 'quantity_discrepancy', "
    "'po_clarification_request', 'general_inquiry', 'other_unknown')"
)
_URGENCY_SQL = "suggested_urgency IN ('low', 'medium', 'high', 'critical', 'unknown')"
_REVIEW_STATUS_SQL = (
    "review_status IN ('NOT_REQUIRED', 'PENDING_REVIEW', 'APPROVED', 'REJECTED', 'CORRECTED')"
)


def upgrade() -> None:
    """Create ``supplier_messages`` and ``message_ai_assessments``."""
    op.create_table(
        "supplier_messages",
        sa.Column(
            "message_id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("source_id", sa.String(length=100), nullable=False),
        sa.Column("external_message_id", sa.String(length=255), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("sender_identifier", sa.String(length=255), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("data_origin", sa.String(length=32), nullable=False),
        sa.Column("submitted_by", sa.String(length=255), nullable=False),
        sa.Column("correlation_id", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(btrim(source_id)) > 0",
            name="ck_supplier_messages_source_id_non_blank",
        ),
        sa.CheckConstraint(
            "length(btrim(external_message_id)) > 0",
            name="ck_supplier_messages_external_id_non_blank",
        ),
        sa.CheckConstraint(
            "content_sha256 ~ '^[0-9a-f]{64}$'",
            name="ck_supplier_messages_content_hash",
        ),
        sa.CheckConstraint(
            "length(btrim(submitted_by)) > 0",
            name="ck_supplier_messages_submitted_by_non_blank",
        ),
        sa.PrimaryKeyConstraint("message_id", name="pk_supplier_messages"),
        sa.UniqueConstraint(
            "source_id",
            "external_message_id",
            name="uq_supplier_messages_source_external",
        ),
        schema=_SOURCING_SCHEMA,
    )
    op.create_table(
        "message_ai_assessments",
        sa.Column(
            "assessment_id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("message_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("llm_execution_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("correlation_id", sa.String(length=100), nullable=True),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("schema_version", sa.String(length=64), nullable=False),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("intent", sa.String(length=64), nullable=False),
        sa.Column("suggested_urgency", sa.String(length=16), nullable=False),
        sa.Column("advisory_confidence", sa.Numeric(4, 3), nullable=True),
        sa.Column("extracted_fields", postgresql.JSONB(), nullable=False),
        sa.Column("evidence_spans", postgresql.JSONB(), nullable=False),
        sa.Column("entity_resolution", postgresql.JSONB(), nullable=False),
        sa.Column("validation_checks", postgresql.JSONB(), nullable=False),
        sa.Column("requires_review", sa.Boolean(), nullable=False),
        sa.Column("review_reasons", postgresql.JSONB(), nullable=False),
        sa.Column("review_status", sa.String(length=32), nullable=False),
        sa.Column("reviewed_by", sa.String(length=255), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_correlation_id", sa.String(length=100), nullable=True),
        sa.Column("review_notes", sa.Text(), nullable=True),
        sa.Column("corrected_payload", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(_INTENTS_SQL, name="ck_message_ai_assessments_intent"),
        sa.CheckConstraint(_URGENCY_SQL, name="ck_message_ai_assessments_urgency"),
        sa.CheckConstraint(_REVIEW_STATUS_SQL, name="ck_message_ai_assessments_review_status"),
        sa.CheckConstraint(
            "advisory_confidence IS NULL OR "
            "(advisory_confidence >= 0 AND advisory_confidence <= 1)",
            name="ck_message_ai_assessments_confidence_range",
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["sourcing.supplier_messages.message_id"],
            ondelete="RESTRICT",
            name="fk_message_ai_assessments_message",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["platform.jobs.id"],
            ondelete="RESTRICT",
            name="fk_message_ai_assessments_job",
        ),
        sa.ForeignKeyConstraint(
            ["llm_execution_id"],
            ["platform.llm_executions.execution_id"],
            ondelete="RESTRICT",
            name="fk_message_ai_assessments_llm_execution",
        ),
        sa.PrimaryKeyConstraint("assessment_id", name="pk_message_ai_assessments"),
        sa.UniqueConstraint("message_id", "job_id", name="uq_message_ai_assessments_message_job"),
        schema=_SOURCING_SCHEMA,
    )
    op.create_index(
        "ix_message_ai_assessments_review_status",
        "message_ai_assessments",
        ["review_status"],
        schema=_SOURCING_SCHEMA,
    )


def downgrade() -> None:
    """Drop only the two communication tables (reverse creation order)."""
    op.drop_index(
        "ix_message_ai_assessments_review_status",
        table_name="message_ai_assessments",
        schema=_SOURCING_SCHEMA,
    )
    op.drop_table("message_ai_assessments", schema=_SOURCING_SCHEMA)
    op.drop_table("supplier_messages", schema=_SOURCING_SCHEMA)
