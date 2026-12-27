"""SQLAlchemy Core mirrors for the communication tables (SDD 003 §3).

Mirrors only — never creates schema (INV-015). Cross-schema stub tables let
SQLAlchemy resolve FK targets without owning platform tables.
"""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

_METADATA = MetaData(schema="sourcing")

Table(
    "jobs",
    _METADATA,
    Column("id", UUID(as_uuid=True), primary_key=True),
    schema="platform",
)
Table(
    "llm_executions",
    _METADATA,
    Column("execution_id", UUID(as_uuid=True), primary_key=True),
    schema="platform",
)

supplier_messages = Table(
    "supplier_messages",
    _METADATA,
    Column(
        "message_id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column("source_id", String(100), nullable=False),
    Column("external_message_id", String(255), nullable=False),
    Column("content_sha256", String(64), nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("sender_identifier", String(255)),
    Column("subject", Text),
    Column("body", Text, nullable=False),
    Column("data_origin", String(32), nullable=False),
    Column("submitted_by", String(255), nullable=False),
    Column("correlation_id", String(100)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="ck_supplier_messages_content_hash"),
    UniqueConstraint(
        "source_id", "external_message_id", name="uq_supplier_messages_source_external"
    ),
)

message_ai_assessments = Table(
    "message_ai_assessments",
    _METADATA,
    Column(
        "assessment_id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column(
        "message_id",
        UUID(as_uuid=True),
        ForeignKey("sourcing.supplier_messages.message_id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "job_id",
        UUID(as_uuid=True),
        ForeignKey("platform.jobs.id", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column(
        "llm_execution_id",
        UUID(as_uuid=True),
        ForeignKey("platform.llm_executions.execution_id", ondelete="RESTRICT"),
    ),
    Column("correlation_id", String(100)),
    Column("prompt_version", String(64), nullable=False),
    Column("schema_version", String(64), nullable=False),
    Column("model_id", String(128), nullable=False),
    Column("intent", String(64), nullable=False),
    Column("suggested_urgency", String(16), nullable=False),
    Column("advisory_confidence", Numeric(4, 3)),
    Column("extracted_fields", JSONB, nullable=False),
    Column("evidence_spans", JSONB, nullable=False),
    Column("entity_resolution", JSONB, nullable=False),
    Column("validation_checks", JSONB, nullable=False),
    Column("requires_review", Boolean, nullable=False),
    Column("review_reasons", JSONB, nullable=False),
    Column("review_status", String(32), nullable=False),
    Column("reviewed_by", String(255)),
    Column("reviewed_at", DateTime(timezone=True)),
    Column("review_correlation_id", String(100)),
    Column("review_notes", Text),
    Column("corrected_payload", JSONB),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "review_status IN ('NOT_REQUIRED', 'PENDING_REVIEW', 'APPROVED', 'REJECTED', 'CORRECTED')",
        name="ck_message_ai_assessments_review_status",
    ),
    UniqueConstraint("message_id", "job_id", name="uq_message_ai_assessments_message_job"),
    Index("ix_message_ai_assessments_review_status", "review_status"),
)
