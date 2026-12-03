"""Refresh-run lifecycle and atomic snapshot replacement for `analytics_sourcing`.

Governed by:
- SDD 003 §7: one consistent snapshot per refresh, stale-run abandonment, and a
  duplicate-claim no-op for an already-succeeded job.
- M3-D04.1: full rebuild through DELETE + bulk INSERT under MVCC, never TRUNCATE.
- INV-008: run lifecycle and rebuild writes are separate transactions so an
  interrupted rebuild leaves a `RUNNING` record and no partial rows.
- INV-015: no schema creation; migration `0006` owns the tables.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Final, cast

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .tables import SNAPSHOT_TABLES, refresh_runs

# Fixed advisory-lock key derived from the contract name. Only one refresh may
# hold the transaction-scoped lock at a time.
REFRESH_LOCK_KEY: Final[int] = 4_831_772_301
_BATCH_SIZE: Final[int] = 1_000
_STALE_RUN_THRESHOLD: Final[timedelta] = timedelta(seconds=900)
_ABANDONED_ERROR_CODE: Final[str] = "ANALYTICS_REFRESH_ABANDONED"

RUN_STATUSES: Final[frozenset[str]] = frozenset({"RUNNING", "SUCCEEDED", "FAILED", "ABANDONED"})


class RefreshStoreError(Exception):
    """Base class for refresh-store contract failures."""


class RefreshLockUnavailable(RefreshStoreError):
    """Another refresh transaction currently holds the advisory lock."""


class RefreshAlreadyRunning(RefreshStoreError):
    """A run for the same job is still marked `RUNNING`."""


class RefreshAlreadySucceeded(RefreshStoreError):
    """A successful run already exists for the job and must not be rebuilt."""

    def __init__(self, run_id: uuid.UUID) -> None:
        self.run_id = run_id
        super().__init__("A successful refresh run already exists for this job.")


class PostgresAnalyticsStore:
    """PostgreSQL implementation of the refresh-run lifecycle and snapshot replace."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    # ------------------------------------------------------------------
    # Reads and lifecycle
    # ------------------------------------------------------------------
    def find_succeeded(self, job_id: uuid.UUID) -> dict[str, Any] | None:
        """Return the recorded summary for a succeeded job, else `None`."""
        with Session(self._engine, expire_on_commit=False) as session:
            row = session.execute(
                sa.select(refresh_runs)
                .where(
                    refresh_runs.c.job_id == job_id,
                    refresh_runs.c.status == "SUCCEEDED",
                )
                .order_by(refresh_runs.c.completed_at.desc())
                .limit(1)
            ).first()
            if row is None:
                return None
            return _summary(row)

    def read_cutoff(self) -> datetime:
        """Read the database clock once; every row of the snapshot uses it."""
        with self._engine.connect() as connection:
            value = connection.execute(sa.text("SELECT now()")).scalar_one()
        return _as_utc(value)

    def read_watermark(self) -> datetime | None:
        """Return the latest successful ingestion `completed_at`, if any."""
        statement = sa.text(
            "SELECT max(completed_at) FROM sourcing.ingestion_runs WHERE outcome = 'SUCCEEDED'"
        )
        with self._engine.connect() as connection:
            value = connection.execute(statement).scalar_one_or_none()
        return None if value is None else _as_utc(value)

    def abandon_stale_runs(
        self,
        *,
        threshold: timedelta = _STALE_RUN_THRESHOLD,
        now: datetime | None = None,
    ) -> int:
        """Mark `RUNNING` rows older than the worker lease as `ABANDONED`."""
        reference = _as_utc(now) if now is not None else datetime.now(UTC)
        cutoff = reference - threshold
        statement = (
            sa.update(refresh_runs)
            .where(
                refresh_runs.c.status == "RUNNING",
                refresh_runs.c.started_at < cutoff,
            )
            .values(
                status="ABANDONED",
                completed_at=reference,
                error_code=_ABANDONED_ERROR_CODE,
                error_message="Refresh run exceeded the worker lease before completion.",
            )
        )
        with self._engine.begin() as connection:
            result = connection.execute(statement)
        return int(result.rowcount or 0)

    def start_run(
        self,
        *,
        job_id: uuid.UUID,
        cutoff: datetime,
        watermark: datetime | None,
        kpi_catalog_version: str,
        sla_catalog_version: str,
        sla_config_hash: str,
    ) -> uuid.UUID:
        """Insert a `RUNNING` row and commit it independently of the rebuild.

        A retry of a job whose previous attempt `FAILED` or was `ABANDONED`
        reuses that row rather than violating the unique `job_id` contract.
        """
        with self._engine.begin() as connection:
            existing = connection.execute(
                sa.select(
                    refresh_runs.c.refresh_run_id,
                    refresh_runs.c.status,
                ).where(refresh_runs.c.job_id == job_id)
            ).first()
            if existing is not None:
                if existing.status == "SUCCEEDED":
                    raise RefreshAlreadySucceeded(existing.refresh_run_id)
                if existing.status == "RUNNING":
                    raise RefreshAlreadyRunning(
                        "A refresh run for this job is already in progress."
                    )
                connection.execute(
                    sa.update(refresh_runs)
                    .where(refresh_runs.c.refresh_run_id == existing.refresh_run_id)
                    .values(
                        status="RUNNING",
                        reporting_inputs_complete=False,
                        data_cutoff_at=cutoff,
                        source_ingestion_watermark=watermark,
                        kpi_catalog_version=kpi_catalog_version,
                        sla_catalog_version=sla_catalog_version,
                        sla_config_hash=sla_config_hash,
                        started_at=datetime.now(UTC),
                        completed_at=None,
                        duration_ms=None,
                        row_counts=None,
                        error_code=None,
                        error_message=None,
                    )
                )
                return cast(uuid.UUID, existing.refresh_run_id)

            run_id = connection.execute(
                sa.insert(refresh_runs)
                .values(
                    job_id=job_id,
                    status="RUNNING",
                    reporting_inputs_complete=False,
                    data_cutoff_at=cutoff,
                    source_ingestion_watermark=watermark,
                    kpi_catalog_version=kpi_catalog_version,
                    sla_catalog_version=sla_catalog_version,
                    sla_config_hash=sla_config_hash,
                    started_at=datetime.now(UTC),
                )
                .returning(refresh_runs.c.refresh_run_id)
            ).scalar_one()
        return cast(uuid.UUID, run_id)

    def finish_run(
        self,
        run_id: uuid.UUID,
        *,
        status: str,
        duration_ms: int | None = None,
        row_counts: Mapping[str, int] | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> None:
        """Record the terminal state in its own committed transaction."""
        if status not in RUN_STATUSES - {"RUNNING"}:
            raise RefreshStoreError(f"Invalid terminal refresh status: {status!r}.")
        with self._engine.begin() as connection:
            connection.execute(
                sa.update(refresh_runs)
                .where(refresh_runs.c.refresh_run_id == run_id)
                .values(
                    status=status,
                    reporting_inputs_complete=(status == "SUCCEEDED"),
                    completed_at=datetime.now(UTC),
                    duration_ms=duration_ms,
                    row_counts=None if row_counts is None else dict(row_counts),
                    error_code=error_code,
                    error_message=error_message,
                )
            )

    # ------------------------------------------------------------------
    # Snapshot replacement
    # ------------------------------------------------------------------
    def replace_snapshot(
        self,
        run_id: uuid.UUID,
        cutoff: datetime,
        rows: Mapping[str, Sequence[Mapping[str, Any]]],
        *,
        budget_check: Callable[[], None] | None = None,
    ) -> dict[str, int]:
        """Replace every snapshot table inside one advisory-locked transaction."""
        if budget_check is not None:
            budget_check()

        counts: dict[str, int] = {}
        with self._engine.begin() as connection:
            acquired = connection.execute(
                sa.text("SELECT pg_try_advisory_xact_lock(:key)"),
                {"key": REFRESH_LOCK_KEY},
            ).scalar_one()
            if not acquired:
                raise RefreshLockUnavailable("Another analytics refresh holds the lock.")

            for table in reversed(SNAPSHOT_TABLES):
                connection.execute(sa.delete(table))

            for table in SNAPSHOT_TABLES:
                batch = rows.get(table.name, ())
                inserted = 0
                for start in range(0, len(batch), _BATCH_SIZE):
                    if budget_check is not None:
                        budget_check()
                    chunk = list(batch[start : start + _BATCH_SIZE])
                    if chunk:
                        connection.execute(sa.insert(table), chunk)
                    inserted += len(chunk)
                counts[table.name] = inserted

        return counts


def _summary(row: sa.Row[Any]) -> dict[str, Any]:
    """Convert a `refresh_runs` row into a stable, JSON-friendly summary."""
    row_counts = row._mapping["row_counts"]
    return {
        "refresh_run_id": str(row._mapping["refresh_run_id"]),
        "job_id": str(row._mapping["job_id"]),
        "status": row._mapping["status"],
        "data_cutoff_at": _iso(row._mapping["data_cutoff_at"]),
        "source_ingestion_watermark": _iso(row._mapping["source_ingestion_watermark"]),
        "kpi_catalog_version": row._mapping["kpi_catalog_version"],
        "sla_catalog_version": row._mapping["sla_catalog_version"],
        "sla_config_hash": row._mapping["sla_config_hash"],
        "duration_ms": row._mapping["duration_ms"],
        "row_counts": {} if row_counts is None else dict(row_counts),
    }


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime | None) -> str | None:
    return None if value is None else _as_utc(value).isoformat()


__all__ = [
    "PostgresAnalyticsStore",
    "REFRESH_LOCK_KEY",
    "RefreshAlreadyRunning",
    "RefreshAlreadySucceeded",
    "RefreshLockUnavailable",
    "RefreshStoreError",
    "RUN_STATUSES",
]
