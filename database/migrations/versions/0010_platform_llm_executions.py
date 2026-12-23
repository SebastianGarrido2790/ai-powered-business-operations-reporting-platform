"""Create the append-only LLM execution metadata table.

Revision ID: 0010_platform_llm_executions
Revises: 0009_sourcing_anomaly_signals
Create Date: 2026-12-22

Governed by:
- SDD 001 §3 / FR-LG-05: metadata-only platform.llm_executions contract.
- D-01.1: Platform Core owns execution/cost tracking; no raw prompts,
  message bodies, completions, or secrets are stored.
- ADR-003: PostgreSQL is the authoritative structured store.
- INV-015: additive, reversible migration; no existing object changes.
"""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_platform_llm_executions"
down_revision: str | None = "0009_sourcing_anomaly_signals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PLATFORM_SCHEMA: Final[str] = "platform"


def upgrade() -> None:
    """Create ``platform.llm_executions`` with checks and indexes."""
    op.create_table(
        "llm_executions",
        sa.Column(
            "execution_id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("task_name", sa.String(length=128), nullable=False),
        sa.Column("module_id", sa.String(length=100), nullable=False),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("correlation_id", sa.String(length=100), nullable=True),
        sa.Column("prompt_version", sa.String(length=64), nullable=False),
        sa.Column("schema_version", sa.String(length=64), nullable=False),
        sa.Column("pricing_version", sa.String(length=64), nullable=True),
        sa.Column("input_tokens", sa.BigInteger(), nullable=True),
        sa.Column("output_tokens", sa.BigInteger(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("latency_ms", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("outcome IN ('SUCCEEDED', 'FAILED')", name="ck_llm_executions_outcome"),
        sa.CheckConstraint("latency_ms >= 0", name="ck_llm_executions_latency_non_negative"),
        sa.CheckConstraint(
            "input_tokens IS NULL OR input_tokens >= 0",
            name="ck_llm_executions_input_tokens_non_negative",
        ),
        sa.CheckConstraint(
            "output_tokens IS NULL OR output_tokens >= 0",
            name="ck_llm_executions_output_tokens_non_negative",
        ),
        sa.CheckConstraint(
            "estimated_cost_usd IS NULL OR estimated_cost_usd >= 0",
            name="ck_llm_executions_cost_non_negative",
        ),
        sa.CheckConstraint(
            "length(btrim(provider)) > 0", name="ck_llm_executions_provider_non_blank"
        ),
        sa.CheckConstraint("length(btrim(model_id)) > 0", name="ck_llm_executions_model_non_blank"),
        sa.CheckConstraint("length(btrim(task_name)) > 0", name="ck_llm_executions_task_non_blank"),
        sa.CheckConstraint(
            "length(btrim(module_id)) > 0", name="ck_llm_executions_module_non_blank"
        ),
        sa.CheckConstraint(
            "length(btrim(prompt_version)) > 0",
            name="ck_llm_executions_prompt_version_non_blank",
        ),
        sa.CheckConstraint(
            "length(btrim(schema_version)) > 0",
            name="ck_llm_executions_schema_version_non_blank",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["platform.jobs.id"],
            ondelete="RESTRICT",
            name="fk_llm_executions_job",
        ),
        sa.PrimaryKeyConstraint("execution_id", name="pk_llm_executions"),
        schema=_PLATFORM_SCHEMA,
    )
    op.execute(
        "CREATE INDEX ix_llm_executions_module_created "
        "ON platform.llm_executions (module_id, created_at DESC)"
    )
    op.create_index(
        "ix_llm_executions_job_id",
        "llm_executions",
        ["job_id"],
        schema=_PLATFORM_SCHEMA,
    )


def downgrade() -> None:
    """Drop only ``platform.llm_executions``."""
    op.drop_index("ix_llm_executions_job_id", table_name="llm_executions", schema=_PLATFORM_SCHEMA)
    op.drop_index(
        "ix_llm_executions_module_created",
        table_name="llm_executions",
        schema=_PLATFORM_SCHEMA,
    )
    op.drop_table("llm_executions", schema=_PLATFORM_SCHEMA)
