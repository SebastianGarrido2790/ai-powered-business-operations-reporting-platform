"""Create the authoritative anomaly-signal table, BI view, and grants.

Revision ID: 0009_sourcing_anomaly_signals
Revises: 0008_report_validation_correlation
Create Date: 2026-12-17

Governed by:
- SDD 003 §4.1 / FR-AP-01..07: exact D-03 signal columns, checks, natural-key
  uniqueness, explicit-column BI view, and view-only BI reader access.
- SDD 003 AC-01..04: reversible additive migration; no existing object changes.
- ADR-003: PostgreSQL owns authoritative signal state.
- ADR-010: BI reads a stable derived view, never the authoritative table.
- INV-015: hand-written, versioned migration; no startup DDL.
"""

from collections.abc import Sequence
from typing import Final

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_sourcing_anomaly_signals"
down_revision: str | None = "0008_report_validation_correlation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SOURCING_SCHEMA: Final[str] = "sourcing"
_ANALYTICS_SCHEMA: Final[str] = "analytics_sourcing"
_ROLE: Final[str] = "bopf_bi_reader"


def upgrade() -> None:
    """Create the anomaly-signal table and read-only BI view."""
    op.create_table(
        "anomaly_signals",
        sa.Column(
            "signal_id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("use_case", sa.String(length=32), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("supplier_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("detection_period", sa.Date(), nullable=False),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("classification", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("deviation_value", sa.Numeric(18, 4), nullable=True),
        sa.Column("baseline_value", sa.Numeric(18, 4), nullable=True),
        sa.Column("baseline_basis", sa.String(length=16), nullable=True),
        sa.Column("detection_method", sa.String(length=64), nullable=False),
        sa.Column("detection_version", sa.String(length=128), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column(
            "suppressed",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("signal_id", name="pk_anomaly_signals"),
        sa.UniqueConstraint(
            "use_case",
            "entity_type",
            "entity_id",
            "detection_period",
            "detection_method",
            name="uq_anomaly_signals_natural_key",
        ),
        sa.CheckConstraint(
            "use_case IN ('price_deviation', 'lead_time', 'response_time')",
            name="ck_anomaly_signals_use_case",
        ),
        sa.CheckConstraint(
            "entity_type IN ('purchase_order', 'quote', 'delivery')",
            name="ck_anomaly_signals_entity_type",
        ),
        sa.CheckConstraint(
            "(use_case = 'price_deviation' AND entity_type = 'purchase_order') OR "
            "(use_case = 'lead_time' AND entity_type = 'delivery') OR "
            "(use_case = 'response_time' AND entity_type = 'quote')",
            name="ck_anomaly_signals_use_case_entity_type",
        ),
        sa.CheckConstraint(
            "classification IN ('ANOMALY', 'NORMAL', 'INSUFFICIENT_DATA')",
            name="ck_anomaly_signals_classification",
        ),
        sa.CheckConstraint(
            "severity IN ('HIGH', 'MEDIUM', 'LOW', 'NONE')",
            name="ck_anomaly_signals_severity",
        ),
        sa.CheckConstraint(
            "baseline_basis IS NULL OR baseline_basis IN ('supplier', 'category', 'global')",
            name="ck_anomaly_signals_baseline_basis",
        ),
        sa.CheckConstraint(
            "EXTRACT(DAY FROM detection_period) = 1",
            name="ck_anomaly_signals_detection_period_first_day",
        ),
        sa.CheckConstraint(
            "detection_method ~ '[^[:space:]]'",
            name="ck_anomaly_signals_detection_method",
        ),
        sa.CheckConstraint(
            "detection_version ~ '[^[:space:]]'",
            name="ck_anomaly_signals_detection_version",
        ),
        sa.CheckConstraint(
            "jsonb_typeof(evidence) = 'object'",
            name="ck_anomaly_signals_evidence_object",
        ),
        schema=_SOURCING_SCHEMA,
    )

    op.execute(
        f"CREATE INDEX ix_anomaly_signals_period_order ON {_SOURCING_SCHEMA}.anomaly_signals "
        "(detection_period DESC, use_case, entity_type, entity_id, "
        "detection_method, signal_id)"
    )
    op.create_index(
        "ix_anomaly_signals_supplier_period",
        "anomaly_signals",
        ["supplier_id", "detection_period"],
        schema=_SOURCING_SCHEMA,
    )
    op.create_index(
        "ix_anomaly_signals_severity_classification",
        "anomaly_signals",
        ["severity", "classification"],
        schema=_SOURCING_SCHEMA,
    )

    op.execute(
        f"CREATE VIEW {_ANALYTICS_SCHEMA}.v_anomaly_signals AS "
        "SELECT signal_id, use_case, entity_type, entity_id, supplier_id, "
        "detection_period, detected_at, classification, severity, deviation_value, "
        "baseline_value, baseline_basis, detection_method, detection_version, "
        f"evidence, suppressed FROM {_SOURCING_SCHEMA}.anomaly_signals"
    )

    op.execute(f"REVOKE ALL ON SCHEMA {_SOURCING_SCHEMA} FROM {_ROLE}")
    op.execute(f"REVOKE ALL ON TABLE {_SOURCING_SCHEMA}.anomaly_signals FROM {_ROLE}, PUBLIC")
    op.execute(f"REVOKE ALL ON TABLE {_ANALYTICS_SCHEMA}.v_anomaly_signals FROM {_ROLE}, PUBLIC")
    op.execute(f"GRANT SELECT ON {_ANALYTICS_SCHEMA}.v_anomaly_signals TO {_ROLE}")


def downgrade() -> None:
    """Remove the BI view and signal table without touching prior objects."""
    op.execute(f"DROP VIEW IF EXISTS {_ANALYTICS_SCHEMA}.v_anomaly_signals")
    op.drop_table("anomaly_signals", schema=_SOURCING_SCHEMA)
