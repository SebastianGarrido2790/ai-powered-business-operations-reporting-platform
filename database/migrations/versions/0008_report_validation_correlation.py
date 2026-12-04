"""Retain the correlation identifier for executive report validation.

Revision ID: 0008_report_validation_correlation
Revises: 0007_sourcing_reports
Create Date: 2026-12-03

Governed by:
- SDD 005 §5: validation changes retain caller identity and correlation IDs.
- INV-012 / INV-014: human executive validation is auditable and traceable.
- INV-015: additive, reversible schema migration.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_report_validation_correlation"
down_revision: str | None = "0007_sourcing_reports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SCHEMA = "analytics_sourcing"


def upgrade() -> None:
    """Add distinct audit correlation for the executive validation action."""
    op.add_column(
        "report_runs",
        sa.Column("validation_correlation_id", sa.String(length=100), nullable=True),
        schema=_SCHEMA,
    )
    op.execute(
        f"""
        CREATE FUNCTION {_SCHEMA}.protect_report_validation_audit()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF OLD.validated_at IS NOT NULL AND (
                NEW.validated_by IS DISTINCT FROM OLD.validated_by
                OR NEW.validated_at IS DISTINCT FROM OLD.validated_at
                OR NEW.validation_notes IS DISTINCT FROM OLD.validation_notes
                OR NEW.validation_correlation_id IS DISTINCT FROM OLD.validation_correlation_id
            ) THEN
                RAISE EXCEPTION 'report validation audit is immutable'
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$;
        CREATE TRIGGER trg_report_runs_validation_audit_immutable
        BEFORE UPDATE ON {_SCHEMA}.report_runs
        FOR EACH ROW EXECUTE FUNCTION {_SCHEMA}.protect_report_validation_audit();
        """
    )


def downgrade() -> None:
    """Remove validation-action correlation and its audit immutability guard."""
    op.execute(
        f"DROP TRIGGER IF EXISTS trg_report_runs_validation_audit_immutable "
        f"ON {_SCHEMA}.report_runs"
    )
    op.execute(f"DROP FUNCTION IF EXISTS {_SCHEMA}.protect_report_validation_audit()")
    op.drop_column("report_runs", "validation_correlation_id", schema=_SCHEMA)
