"""Filtered, deterministically ordered reads for anomaly signals.

Governed by:
- SDD 003 FR-AP-21..23 / plan §1.6: bounded pages ordered by
  `(detection_period DESC, use_case, entity_type, entity_id, detection_method,
  signal_id)` with optional filters.
- INV-006 / INV-015: reads authoritative rows through the metadata mirror;
  never creates schema and never writes.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Final

import sqlalchemy as sa
from sqlalchemy.engine import Engine

from .tables import anomaly_signals

MAX_FETCH_ROWS: Final[int] = 201


class AnomalyReadError(ValueError):
    """Invalid anomaly-signal read filters or page bounds."""


class AnomalyReadStore:
    """Read bounded pages of persisted anomaly signals."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list_signals(
        self,
        *,
        use_case: str | None = None,
        supplier_id: uuid.UUID | None = None,
        severity: str | None = None,
        classification: str | None = None,
        period_from: date | None = None,
        period_to: date | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Return at most `limit` signals matching the validated filters."""
        _validate_page(limit, offset)
        _validate_periods(period_from, period_to)

        conditions: list[Any] = []
        if use_case is not None:
            conditions.append(anomaly_signals.c.use_case == use_case)
        if supplier_id is not None:
            conditions.append(anomaly_signals.c.supplier_id == supplier_id)
        if severity is not None:
            conditions.append(anomaly_signals.c.severity == severity)
        if classification is not None:
            conditions.append(anomaly_signals.c.classification == classification)
        if period_from is not None:
            conditions.append(anomaly_signals.c.detection_period >= period_from)
        if period_to is not None:
            conditions.append(anomaly_signals.c.detection_period <= period_to)

        statement = sa.select(anomaly_signals)
        if conditions:
            statement = statement.where(sa.and_(*conditions))
        statement = (
            statement.order_by(
                anomaly_signals.c.detection_period.desc(),
                anomaly_signals.c.use_case,
                anomaly_signals.c.entity_type,
                anomaly_signals.c.entity_id,
                anomaly_signals.c.detection_method,
                anomaly_signals.c.signal_id,
            )
            .limit(limit)
            .offset(offset)
        )
        with self._engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        return [dict(row) for row in rows]


def _validate_page(limit: int, offset: int) -> None:
    if limit < 1 or limit > MAX_FETCH_ROWS:
        raise AnomalyReadError(f"limit must be between 1 and {MAX_FETCH_ROWS}.")
    if offset < 0:
        raise AnomalyReadError("offset must be non-negative.")


def _validate_periods(period_from: date | None, period_to: date | None) -> None:
    if period_from is not None and period_from.day != 1:
        raise AnomalyReadError("period_from must be the first day of a calendar month.")
    if period_to is not None and period_to.day != 1:
        raise AnomalyReadError("period_to must be the first day of a calendar month.")
    if period_from is not None and period_to is not None and period_to < period_from:
        raise AnomalyReadError("period_to must not precede period_from.")


__all__ = ["AnomalyReadError", "AnomalyReadStore", "MAX_FETCH_ROWS"]
