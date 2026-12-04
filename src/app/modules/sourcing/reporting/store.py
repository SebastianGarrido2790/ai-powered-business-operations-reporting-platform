"""Report-run persistence and lifecycle transitions."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from datetime import UTC, date, datetime, time
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.orm import Session

from app.core.reporting import DataSnapshotRef, PublicationStatus, ReportingPeriod
from app.modules.sourcing.analytics.tables import agg_operational_risks, refresh_runs

from .tables import report_runs
from .types import ReportGenerationStatus, ReportRun, ReportType


class ReportStoreError(Exception):
    """Base class for report persistence contract failures."""


class ReportNotFound(ReportStoreError):
    """The requested report run does not exist."""


class ReportDataUnavailable(ReportStoreError):
    """No successful analytics refresh can cover the requested period."""


class ReportSnapshotIncomplete(ReportStoreError):
    """The current analytics snapshot lacks Stage 4 report inputs."""


class ReportRefreshInProgress(ReportStoreError):
    """The active analytics snapshot is being replaced and is not reportable yet."""


class ReportTransitionRejected(ReportStoreError):
    """A report lifecycle transition is invalid or no longer applicable."""


class ReportRunStore:
    """Typed report-run persistence over the `analytics_sourcing` schema."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @staticmethod
    def by_id(connection: Connection, report_id: uuid.UUID) -> ReportRun | None:
        row = (
            connection.execute(sa.select(report_runs).where(report_runs.c.id == report_id))
            .mappings()
            .first()
        )
        return None if row is None else _to_report_run(row)

    @staticmethod
    def by_job_id(connection: Connection, job_id: uuid.UUID) -> ReportRun | None:
        row = (
            connection.execute(sa.select(report_runs).where(report_runs.c.job_id == job_id))
            .mappings()
            .first()
        )
        return None if row is None else _to_report_run(row)

    @staticmethod
    def by_idempotency(
        connection: Connection,
        *,
        submitted_by: str,
        idempotency_key: str,
    ) -> ReportRun | None:
        row = (
            connection.execute(
                sa.select(report_runs).where(
                    report_runs.c.submitted_by == submitted_by,
                    report_runs.c.idempotency_key == idempotency_key,
                )
            )
            .mappings()
            .first()
        )
        return None if row is None else _to_report_run(row)

    @staticmethod
    def max_revision(
        session: Session,
        *,
        report_type: ReportType,
        period_start: date,
        period_end: date,
    ) -> int:
        value = session.scalar(
            sa.select(sa.func.max(report_runs.c.revision_number)).where(
                report_runs.c.report_type == report_type.value,
                report_runs.c.period_start == period_start,
                report_runs.c.period_end == period_end,
            )
        )
        return 0 if value is None else int(value)

    @staticmethod
    def latest_refresh(
        connection: Connection,
        *,
        period_end: date,
    ) -> RowMapping | None:
        """Return the latest successful refresh whose cutoff covers period end."""
        earliest_covering_cutoff = datetime.combine(period_end, time.min, tzinfo=UTC)
        snapshot_id = connection.execute(
            sa.select(agg_operational_risks.c.refresh_run_id).limit(1)
        ).scalar_one_or_none()
        if snapshot_id is None:
            return None
        row = (
            connection.execute(
                sa.select(refresh_runs)
                .where(
                    refresh_runs.c.refresh_run_id == snapshot_id,
                )
                .limit(1)
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        if row["status"] == "RUNNING":
            raise ReportRefreshInProgress("An analytics refresh is still replacing the snapshot.")
        if row["status"] != "SUCCEEDED" or row["data_cutoff_at"] < earliest_covering_cutoff:
            return None
        return row

    @staticmethod
    def latest_refresh_in_session(
        session: Session,
        *,
        period_end: date,
    ) -> RowMapping | None:
        earliest_covering_cutoff = datetime.combine(period_end, time.min, tzinfo=UTC)
        snapshot_id = session.scalar(sa.select(agg_operational_risks.c.refresh_run_id).limit(1))
        if snapshot_id is None:
            return None
        row = (
            session.execute(
                sa.select(refresh_runs)
                .where(
                    refresh_runs.c.refresh_run_id == snapshot_id,
                )
                .limit(1)
            )
            .mappings()
            .first()
        )
        if row is None:
            return None
        if row["status"] == "RUNNING":
            raise ReportRefreshInProgress("An analytics refresh is still replacing the snapshot.")
        if row["status"] != "SUCCEEDED" or row["data_cutoff_at"] < earliest_covering_cutoff:
            return None
        return row

    @staticmethod
    def create_in_session(session: Session, values: Mapping[str, Any]) -> ReportRun:
        report_id = values.get("id", uuid.uuid4())
        payload = dict(values)
        payload["id"] = report_id
        session.execute(sa.insert(report_runs).values(payload))
        row = (
            session.execute(sa.select(report_runs).where(report_runs.c.id == report_id))
            .mappings()
            .one()
        )
        return _to_report_run(row)

    def get(self, report_id: uuid.UUID) -> ReportRun | None:
        with self._engine.connect() as connection:
            return self.by_id(connection, report_id)

    def get_by_job_id(self, job_id: uuid.UUID) -> ReportRun | None:
        with self._engine.connect() as connection:
            return self.by_job_id(connection, job_id)

    def get_by_idempotency(self, submitted_by: str, idempotency_key: str) -> ReportRun | None:
        with self._engine.connect() as connection:
            return self.by_idempotency(
                connection,
                submitted_by=submitted_by,
                idempotency_key=idempotency_key,
            )

    def list_reports(
        self,
        *,
        report_type: ReportType | None = None,
        publication_status: PublicationStatus | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        include_drafts: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ReportRun], int]:
        if limit < 1 or limit > 100:
            raise ValueError("limit must be between 1 and 100.")
        if offset < 0:
            raise ValueError("offset must be non-negative.")
        if from_date is not None and to_date is not None and to_date < from_date:
            raise ValueError("to_date must not precede from_date.")
        conditions: list[Any] = []
        if report_type is not None:
            conditions.append(report_runs.c.report_type == report_type.value)
        if publication_status is not None:
            conditions.append(report_runs.c.publication_status == publication_status.value)
        if from_date is not None:
            conditions.append(report_runs.c.period_start >= from_date)
        if to_date is not None:
            conditions.append(report_runs.c.period_end <= to_date)
        if not include_drafts:
            conditions.append(report_runs.c.publication_status != PublicationStatus.DRAFT.value)
        where = sa.and_(*conditions) if conditions else sa.true()
        with self._engine.connect() as connection:
            total = int(
                connection.execute(
                    sa.select(sa.func.count()).select_from(report_runs).where(where)
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    sa.select(report_runs)
                    .where(where)
                    .order_by(report_runs.c.created_at.desc(), report_runs.c.id.desc())
                    .limit(limit)
                    .offset(offset)
                )
                .mappings()
                .all()
            )
        return [_to_report_run(row) for row in rows], total

    @staticmethod
    def try_generation_lock(connection: Connection, report_id: uuid.UUID) -> bool:
        result = connection.execute(
            sa.text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"report-generation:{report_id}"},
        ).scalar_one()
        return bool(result)

    @staticmethod
    def complete_on_connection(
        connection: Connection,
        report_id: uuid.UUID,
        *,
        analytics_refresh_run_id: uuid.UUID,
        data_cutoff_at: datetime,
        kpi_catalog_version: str,
        sla_catalog_version: str | None,
        kpi_snapshot: Mapping[str, Any],
        risk_summary: Mapping[str, Any],
        evidence_refs: Mapping[str, Any],
        publication_status: PublicationStatus,
        duration_ms: int,
    ) -> ReportRun:
        result = connection.execute(
            sa.update(report_runs)
            .where(
                report_runs.c.id == report_id,
                report_runs.c.generation_status == ReportGenerationStatus.RUNNING.value,
            )
            .values(
                analytics_refresh_run_id=analytics_refresh_run_id,
                data_cutoff_at=data_cutoff_at,
                kpi_catalog_version=kpi_catalog_version,
                sla_catalog_version=sla_catalog_version,
                kpi_snapshot=dict(kpi_snapshot),
                risk_summary=dict(risk_summary),
                evidence_refs=dict(evidence_refs),
                narrative=sa.null(),
                generation_status=ReportGenerationStatus.COMPLETED.value,
                publication_status=publication_status.value,
                completed_at=sa.func.now(),
                duration_ms=duration_ms,
                error_code=None,
                error_message=None,
                updated_at=sa.func.now(),
            )
        )
        if result.rowcount != 1:
            raise ReportTransitionRejected("Report is no longer in the RUNNING state.")
        report = ReportRunStore.by_id(connection, report_id)
        if report is None:
            raise ReportNotFound("Report run disappeared during generation.")
        return report

    def record_failure(
        self,
        report_id: uuid.UUID,
        *,
        error_code: str,
        error_message: str,
        terminal: bool,
        duration_ms: int,
    ) -> None:
        with self._engine.begin() as connection:
            values: dict[str, Any] = {
                "error_code": error_code,
                "error_message": error_message,
                "updated_at": sa.func.now(),
            }
            if terminal:
                values.update(
                    generation_status=ReportGenerationStatus.FAILED.value,
                    completed_at=sa.func.now(),
                    duration_ms=duration_ms,
                )
            connection.execute(
                sa.update(report_runs)
                .where(
                    report_runs.c.id == report_id,
                    report_runs.c.generation_status == ReportGenerationStatus.RUNNING.value,
                )
                .values(**values)
            )

    def summary(self, report: ReportRun) -> dict[str, Any]:
        return {
            "report_id": str(report.id),
            "job_id": str(report.job_id),
            "report_type": report.report_type.value,
            "period_start": report.period.period_start.isoformat(),
            "period_end": report.period.period_end.isoformat(),
            "revision_number": report.revision_number,
            "generation_status": report.generation_status.value,
            "publication_status": report.publication_status.value,
            "analytics_refresh_run_id": str(report.data_snapshot.snapshot_id),
            "data_cutoff_at": report.data_snapshot.data_cutoff_at.isoformat(),
            "kpi_catalog_version": report.data_snapshot.kpi_catalog_version,
            "sla_catalog_version": report.data_snapshot.sla_catalog_version,
            "duration_ms": report.duration_ms,
            "error_code": report.error_code,
        }


def _to_report_run(row: RowMapping) -> ReportRun:
    report_type = ReportType(str(row["report_type"]))
    data_cutoff_at = cast(datetime, row["data_cutoff_at"])
    return ReportRun(
        id=cast(uuid.UUID, row["id"]),
        job_id=cast(uuid.UUID, row["job_id"]),
        report_type=report_type,
        period=ReportingPeriod(
            period_start=cast(date, row["period_start"]),
            period_end=cast(date, row["period_end"]),
            cadence=report_type.cadence,
        ),
        supplier_id=cast(uuid.UUID | None, row["supplier_id"]),
        data_snapshot=DataSnapshotRef(
            snapshot_id=cast(uuid.UUID, row["analytics_refresh_run_id"]),
            data_cutoff_at=data_cutoff_at,
            kpi_catalog_version=str(row["kpi_catalog_version"]),
            sla_catalog_version=(
                None if row["sla_catalog_version"] is None else str(row["sla_catalog_version"])
            ),
        ),
        revision_number=int(row["revision_number"]),
        idempotency_key=str(row["idempotency_key"]),
        submitted_by=str(row["submitted_by"]),
        correlation_id=cast(str | None, row["correlation_id"]),
        kpi_snapshot=_json_object(row["kpi_snapshot"]),
        risk_summary=_json_object(row["risk_summary"]),
        evidence_refs=_json_object(row["evidence_refs"]),
        narrative=_json_object(row["narrative"]),
        generation_status=ReportGenerationStatus(str(row["generation_status"])),
        publication_status=PublicationStatus(str(row["publication_status"])),
        validated_by=cast(str | None, row["validated_by"]),
        validated_at=cast(datetime | None, row["validated_at"]),
        validation_correlation_id=cast(str | None, row["validation_correlation_id"]),
        validation_notes=cast(str | None, row["validation_notes"]),
        error_code=cast(str | None, row["error_code"]),
        error_message=cast(str | None, row["error_message"]),
        started_at=cast(datetime, row["started_at"]),
        completed_at=cast(datetime | None, row["completed_at"]),
        duration_ms=cast(int | None, row["duration_ms"]),
        created_at=cast(datetime, row["created_at"]),
        updated_at=cast(datetime, row["updated_at"]),
    )


def _json_object(value: object) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ReportStoreError("Stored report snapshot has an invalid JSON shape.")
    return cast(dict[str, Any], value)


__all__ = [
    "ReportDataUnavailable",
    "ReportNotFound",
    "ReportRunStore",
    "ReportSnapshotIncomplete",
    "ReportStoreError",
    "ReportTransitionRejected",
]
