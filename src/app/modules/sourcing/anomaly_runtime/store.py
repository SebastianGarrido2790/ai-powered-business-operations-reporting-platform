"""Transactional month-snapshot replacement for anomaly signals.

Governed by:
- SDD 003 §1.4 / FR-AP-13..16:
  - one transaction per detection month and method;
  - transaction-scoped advisory lock keyed to `(detection_period, method)`;
  - natural-key upsert preserving `signal_id` and `suppressed`;
  - stale-row deletion for the same period and method, including zero
    results;
  - replay lookup by the job identifier retained in `evidence`.
- INV-006: PostgreSQL is authoritative; this store never reads curated state
  or classifies observations.
- INV-015: metadata mirrors migration `0009`; no schema creation.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Final

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Engine

from .tables import anomaly_signals

LOCK_NAMESPACE: Final[str] = "sourcing.anomaly_signals"
_LOCK_KEY_BYTES: Final[int] = 8


class AnomalyStoreError(ValueError):
    """Invalid input to the anomaly-signal snapshot store."""


@dataclass(frozen=True)
class SignalRow:
    """One classified signal ready for persistence."""

    use_case: str
    entity_type: str
    entity_id: uuid.UUID
    supplier_id: uuid.UUID
    detection_period: date
    classification: str
    severity: str
    deviation_value: Decimal | None
    baseline_value: Decimal | None
    baseline_basis: str | None
    detection_method: str
    detection_version: str
    evidence: dict[str, Any]


def advisory_lock_key(detection_period: date, detection_method: str) -> int:
    """Return a deterministic signed 64-bit key for one period and method."""
    material = f"{LOCK_NAMESPACE}\0{detection_period.isoformat()}\0{detection_method}"
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    return int.from_bytes(digest[:_LOCK_KEY_BYTES], "big", signed=True)


def build_summary(
    *,
    job_id: uuid.UUID,
    detection_period: date,
    detection_method: str,
    use_cases: Sequence[str],
    classifications: Sequence[str],
    severities: Sequence[str],
) -> dict[str, Any]:
    """Build the stable JSON-friendly summary returned by the handler."""
    return {
        "job_id": str(job_id),
        "detection_period": detection_period.isoformat(),
        "detection_method": detection_method,
        "signal_count": len(use_cases),
        "counts": {
            "use_case": _counts(use_cases),
            "classification": _counts(classifications),
            "severity": _counts(severities),
        },
    }


def summarize_rows(
    rows: Sequence[SignalRow],
    *,
    job_id: uuid.UUID,
    detection_period: date,
    detection_method: str,
) -> dict[str, Any]:
    """Summarize a just-persisted row set with the same shape as replay."""
    return build_summary(
        job_id=job_id,
        detection_period=detection_period,
        detection_method=detection_method,
        use_cases=[row.use_case for row in rows],
        classifications=[row.classification for row in rows],
        severities=[row.severity for row in rows],
    )


class PostgresAnomalyStore:
    """PostgreSQL implementation of atomic anomaly-signal snapshot replacement."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def find_replay_summary(
        self,
        *,
        job_id: uuid.UUID,
        detection_period: date,
        detection_method: str,
    ) -> dict[str, Any] | None:
        """Return the summary already recorded for this job, or `None`."""
        _validate_period_and_method(detection_period, detection_method)
        statement = sa.select(
            anomaly_signals.c.use_case,
            anomaly_signals.c.classification,
            anomaly_signals.c.severity,
        ).where(
            anomaly_signals.c.detection_period == detection_period,
            anomaly_signals.c.detection_method == detection_method,
            anomaly_signals.c.evidence["job_id"].astext == str(job_id),
        )
        with self._engine.connect() as connection:
            rows = connection.execute(statement).all()
        if not rows:
            return None
        return build_summary(
            job_id=job_id,
            detection_period=detection_period,
            detection_method=detection_method,
            use_cases=[str(row[0]) for row in rows],
            classifications=[str(row[1]) for row in rows],
            severities=[str(row[2]) for row in rows],
        )

    def replace_snapshot(
        self,
        *,
        detection_period: date,
        detection_method: str,
        rows: Sequence[SignalRow],
    ) -> None:
        """Atomically replace the snapshot for one period and method."""
        _validate_period_and_method(detection_period, detection_method)
        _validate_rows(rows, detection_period=detection_period, detection_method=detection_method)

        with self._engine.begin() as connection:
            connection.execute(
                sa.text("SELECT pg_advisory_xact_lock(:key)"),
                {"key": advisory_lock_key(detection_period, detection_method)},
            )

            for row in rows:
                values = _row_values(row)
                statement = pg_insert(anomaly_signals).values(**values)
                statement = statement.on_conflict_do_update(
                    constraint="uq_anomaly_signals_natural_key",
                    set_={
                        "classification": statement.excluded.classification,
                        "severity": statement.excluded.severity,
                        "deviation_value": statement.excluded.deviation_value,
                        "baseline_value": statement.excluded.baseline_value,
                        "baseline_basis": statement.excluded.baseline_basis,
                        "detection_version": statement.excluded.detection_version,
                        "evidence": statement.excluded.evidence,
                        "detected_at": sa.func.now(),
                    },
                )
                connection.execute(statement)

            delete_statement = sa.delete(anomaly_signals).where(
                anomaly_signals.c.detection_period == detection_period,
                anomaly_signals.c.detection_method == detection_method,
            )
            if rows:
                delete_statement = delete_statement.where(
                    sa.tuple_(
                        anomaly_signals.c.use_case,
                        anomaly_signals.c.entity_type,
                        anomaly_signals.c.entity_id,
                        anomaly_signals.c.detection_period,
                        anomaly_signals.c.detection_method,
                    ).notin_(
                        [
                            (
                                row.use_case,
                                row.entity_type,
                                row.entity_id,
                                row.detection_period,
                                row.detection_method,
                            )
                            for row in rows
                        ]
                    )
                )
            connection.execute(delete_statement)

    def count_signals(self) -> int:
        """Return the total persisted signal count (diagnostics/tests)."""
        with self._engine.connect() as connection:
            return int(
                connection.execute(
                    sa.select(sa.func.count()).select_from(anomaly_signals)
                ).scalar_one()
            )


def _validate_period_and_method(detection_period: date, detection_method: str) -> None:
    if detection_period.day != 1:
        raise AnomalyStoreError("detection_period must be the first day of a calendar month.")
    if not detection_method.strip():
        raise AnomalyStoreError("detection_method must not be blank.")


def _validate_rows(
    rows: Sequence[SignalRow],
    *,
    detection_period: date,
    detection_method: str,
) -> None:
    seen: set[tuple[str, str, uuid.UUID, date, str]] = set()
    for row in rows:
        if row.detection_period != detection_period:
            raise AnomalyStoreError("Signal row detection_period does not match the snapshot.")
        if row.detection_method != detection_method:
            raise AnomalyStoreError("Signal row detection_method does not match the snapshot.")
        if not isinstance(row.evidence, dict):
            raise AnomalyStoreError("Signal row evidence must be a JSON object.")
        key = (
            row.use_case,
            row.entity_type,
            row.entity_id,
            row.detection_period,
            row.detection_method,
        )
        if key in seen:
            raise AnomalyStoreError("Signal rows contain a duplicate natural key.")
        seen.add(key)


def _row_values(row: SignalRow) -> dict[str, Any]:
    return {
        "use_case": row.use_case,
        "entity_type": row.entity_type,
        "entity_id": row.entity_id,
        "supplier_id": row.supplier_id,
        "detection_period": row.detection_period,
        "classification": row.classification,
        "severity": row.severity,
        "deviation_value": row.deviation_value,
        "baseline_value": row.baseline_value,
        "baseline_basis": row.baseline_basis,
        "detection_method": row.detection_method,
        "detection_version": row.detection_version,
        "evidence": dict(row.evidence),
    }


def _counts(values: Sequence[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


__all__ = [
    "AnomalyStoreError",
    "LOCK_NAMESPACE",
    "PostgresAnomalyStore",
    "SignalRow",
    "advisory_lock_key",
    "build_summary",
    "summarize_rows",
]
