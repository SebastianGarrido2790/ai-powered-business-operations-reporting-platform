"""SQLAlchemy Core metadata mirroring migration `0009_sourcing_anomaly_signals`.

Governed by:
- SDD 003 §4.1 / FR-AP-01..06: exact persisted signal columns, checks,
  natural-key uniqueness, and read-supporting indexes.
- INV-015: this metadata mirrors the hand-written migration; `create_all()` is
  never called and Alembic remains the only schema authority.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

SCHEMA = "sourcing"

METADATA = sa.MetaData(schema=SCHEMA)

anomaly_signals = sa.Table(
    "anomaly_signals",
    METADATA,
    sa.Column(
        "signal_id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
    ),
    sa.Column("use_case", sa.String(length=32), nullable=False),
    sa.Column("entity_type", sa.String(length=32), nullable=False),
    sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=False),
    sa.Column("supplier_id", postgresql.UUID(as_uuid=True), nullable=False),
    sa.Column("detection_period", sa.Date(), nullable=False),
    sa.Column(
        "detected_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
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
        nullable=False,
        server_default=sa.text("false"),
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
    sa.Index(
        "ix_anomaly_signals_period_order",
        "detection_period",
        "use_case",
        "entity_type",
        "entity_id",
        "detection_method",
        "signal_id",
        postgresql_ops={"detection_period": "DESC"},
    ),
    sa.Index(
        "ix_anomaly_signals_supplier_period",
        "supplier_id",
        "detection_period",
    ),
    sa.Index(
        "ix_anomaly_signals_severity_classification",
        "severity",
        "classification",
    ),
)

__all__ = ["METADATA", "SCHEMA", "anomaly_signals"]
