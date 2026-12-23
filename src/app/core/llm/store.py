"""Append-only ``platform.llm_executions`` store (SDD 001 FR-LG-05, D-01.1).

Metadata only: no raw prompts, bodies, completions, or secrets are ever
accepted by this store — ``LlmExecutionRecord`` has no such fields.
"""

from __future__ import annotations

import uuid

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    func,
    insert,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.engine import Engine

from app.core.llm.types import LlmExecutionRecord

_METADATA = MetaData(schema="platform")

llm_executions = Table(
    "llm_executions",
    _METADATA,
    Column(
        "execution_id",
        UUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid(),
    ),
    Column("provider", String(64), nullable=False),
    Column("model_id", String(128), nullable=False),
    Column("task_name", String(128), nullable=False),
    Column("module_id", String(100), nullable=False),
    Column(
        "job_id",
        UUID(as_uuid=True),
        ForeignKey("platform.jobs.id", ondelete="RESTRICT"),
        nullable=True,
    ),
    Column("correlation_id", String(100), nullable=True),
    Column("prompt_version", String(64), nullable=False),
    Column("schema_version", String(64), nullable=False),
    Column("pricing_version", String(64), nullable=True),
    Column("input_tokens", BigInteger, nullable=True),
    Column("output_tokens", BigInteger, nullable=True),
    Column("estimated_cost_usd", Numeric(12, 6), nullable=True),
    Column("latency_ms", Integer, nullable=False, server_default="0"),
    Column("outcome", String(16), nullable=False),
    Column("error_code", String(64), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("outcome IN ('SUCCEEDED', 'FAILED')", name="ck_llm_executions_outcome"),
    CheckConstraint("latency_ms >= 0", name="ck_llm_executions_latency_non_negative"),
    CheckConstraint(
        "input_tokens IS NULL OR input_tokens >= 0",
        name="ck_llm_executions_input_tokens_non_negative",
    ),
    CheckConstraint(
        "output_tokens IS NULL OR output_tokens >= 0",
        name="ck_llm_executions_output_tokens_non_negative",
    ),
    CheckConstraint(
        "estimated_cost_usd IS NULL OR estimated_cost_usd >= 0",
        name="ck_llm_executions_cost_non_negative",
    ),
    CheckConstraint("length(btrim(provider)) > 0", name="ck_llm_executions_provider_non_blank"),
    CheckConstraint("length(btrim(model_id)) > 0", name="ck_llm_executions_model_non_blank"),
    CheckConstraint("length(btrim(task_name)) > 0", name="ck_llm_executions_task_non_blank"),
    CheckConstraint("length(btrim(module_id)) > 0", name="ck_llm_executions_module_non_blank"),
    CheckConstraint(
        "length(btrim(prompt_version)) > 0",
        name="ck_llm_executions_prompt_version_non_blank",
    ),
    CheckConstraint(
        "length(btrim(schema_version)) > 0",
        name="ck_llm_executions_schema_version_non_blank",
    ),
    Index("ix_llm_executions_module_created", "module_id", "created_at"),
    Index("ix_llm_executions_job_id", "job_id"),
)


class LlmExecutionStore:
    """Append-only writer for LLM execution metadata rows."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def record(self, record: LlmExecutionRecord) -> uuid.UUID:
        """Insert one metadata row in a short independent transaction (Plan §2)."""
        execution_id = record.execution_id or uuid.uuid4()
        values = record.model_dump(exclude_none=False)
        values["execution_id"] = execution_id
        values.pop("created_at", None)
        with self._engine.begin() as connection:
            connection.execute(insert(llm_executions).values(**values))
        return execution_id


__all__ = ["LlmExecutionStore", "llm_executions"]
