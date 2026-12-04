"""Atomic report submission, caller idempotency, and revision assignment."""

from __future__ import annotations

import hashlib
import uuid
from datetime import date
from typing import Any, Protocol

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.persistence.job_store import JobRecord, JobStore
from app.core.reporting import ReportingPeriod

from .store import ReportDataUnavailable, ReportRunStore, ReportSnapshotIncomplete
from .types import ReportSubmissionResult, ReportType

_JOB_TYPE = "sourcing.report_generation"


class ReportJobStore(Protocol):
    """Transactional job creation boundary used by report submission."""

    def create_job_in_session(
        self,
        session: Any,
        job_type: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
        max_attempts: int = 3,
        scheduled_at: Any = None,
    ) -> JobRecord: ...


class ReportSubmissionError(ValueError):
    """Invalid report submission boundary input."""


class ReportSubmissionService:
    """Create a report run and its worker job in one database transaction."""

    def __init__(
        self,
        engine: Engine,
        *,
        job_store: ReportJobStore | None = None,
        run_store: ReportRunStore | None = None,
    ) -> None:
        self._engine = engine
        self._job_store = job_store or JobStore(engine)
        self._run_store = run_store or ReportRunStore(engine)

    def submit_report(
        self,
        *,
        report_type: ReportType | str,
        period: ReportingPeriod,
        submitted_by: str,
        idempotency_key: str,
        correlation_id: str | None = None,
        supplier_id: uuid.UUID | str | None = None,
    ) -> ReportSubmissionResult:
        """Submit a report with caller-scoped idempotency and a new revision.

        `submitted_by` must be a trusted identity subject from the application
        security boundary, not a client-provided actor field. SDD 005 owns that
        authentication and authorization boundary.
        """
        resolved_type = _report_type(report_type)
        caller = _bounded_text(submitted_by, "submitted_by", max_length=255)
        key = _bounded_text(idempotency_key, "idempotency_key", max_length=255)
        correlation = (
            None
            if correlation_id is None
            else _bounded_text(correlation_id, "correlation_id", max_length=100)
        )
        _validate_type_period(resolved_type, period)
        resolved_supplier_id = _supplier_scope(resolved_type, supplier_id)

        try:
            with Session(self._engine, expire_on_commit=False) as session:
                with session.begin():
                    existing = self._run_store.by_idempotency(
                        session.connection(),
                        submitted_by=caller,
                        idempotency_key=key,
                    )
                    if existing is not None:
                        return ReportSubmissionResult(existing, created=False)

                    lock_name = (
                        f"report-revision:{resolved_type.value}:"
                        f"{period.period_start.isoformat()}:{period.period_end.isoformat()}"
                    )
                    session.execute(
                        sa.text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                        {"key": lock_name},
                    )

                    # Recheck after serialization so a concurrent same-key
                    # submission cannot create a second platform job.
                    existing = self._run_store.by_idempotency(
                        session.connection(),
                        submitted_by=caller,
                        idempotency_key=key,
                    )
                    if existing is not None:
                        return ReportSubmissionResult(existing, created=False)

                    refresh = self._run_store.latest_refresh_in_session(
                        session,
                        period_end=period.period_end,
                    )
                    if refresh is None:
                        raise ReportDataUnavailable(
                            "No successful analytics refresh covers the report period."
                        )
                    if not bool(refresh["reporting_inputs_complete"]):
                        raise ReportSnapshotIncomplete(
                            "A complete analytics refresh is required before report submission."
                        )

                    revision = (
                        self._run_store.max_revision(
                            session,
                            report_type=resolved_type,
                            period_start=period.period_start,
                            period_end=period.period_end,
                        )
                        + 1
                    )
                    report_id = uuid.uuid4()
                    job_key = _job_idempotency_key(caller, key)
                    job = self._job_store.create_job_in_session(
                        session,
                        _JOB_TYPE,
                        {
                            "report_run_id": str(report_id),
                            "report_type": resolved_type.value,
                            "period_start": period.period_start.isoformat(),
                            "period_end": period.period_end.isoformat(),
                            "supplier_id": (
                                None if resolved_supplier_id is None else str(resolved_supplier_id)
                            ),
                        },
                        idempotency_key=job_key,
                        correlation_id=correlation,
                    )
                    values = {
                        "id": report_id,
                        "job_id": job.id,
                        "report_type": resolved_type.value,
                        "period_start": period.period_start,
                        "period_end": period.period_end,
                        "supplier_id": resolved_supplier_id,
                        "data_cutoff_at": refresh["data_cutoff_at"],
                        "analytics_refresh_run_id": refresh["refresh_run_id"],
                        "revision_number": revision,
                        "idempotency_key": key,
                        "submitted_by": caller,
                        "correlation_id": correlation,
                        "kpi_catalog_version": refresh["kpi_catalog_version"],
                        "sla_catalog_version": refresh["sla_catalog_version"],
                        "generation_status": "RUNNING",
                        "publication_status": "DRAFT",
                    }
                    report_run = self._run_store.create_in_session(session, values)
                return ReportSubmissionResult(report_run, created=True)
        except IntegrityError:
            # A concurrent same-key request may win the unique constraint while
            # this transaction is building its job/run pair. All local writes
            # have rolled back together; return only the committed winner.
            existing = self._run_store.get_by_idempotency(caller, key)
            if existing is not None:
                return ReportSubmissionResult(existing, created=False)
            raise


def _report_type(value: ReportType | str) -> ReportType:
    try:
        return value if isinstance(value, ReportType) else ReportType(value)
    except ValueError as exc:
        raise ReportSubmissionError("Unsupported report type.") from exc


def _bounded_text(value: str, field: str, *, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ReportSubmissionError(f"{field} must not be blank.")
    if len(cleaned) > max_length:
        raise ReportSubmissionError(f"{field} exceeds the maximum length.")
    return cleaned


def _validate_type_period(report_type: ReportType, period: ReportingPeriod) -> None:
    if not isinstance(period, ReportingPeriod):
        raise ReportSubmissionError("A validated reporting period is required.")
    if report_type.cadence is not period.cadence:
        raise ReportSubmissionError("Report type and period cadence do not match.")
    if report_type is ReportType.MONTHLY_EXECUTIVE_SUMMARY:
        if (
            period.period_start.day != 1
            or period.period_start.year != period.period_end.year
            or period.period_start.month != period.period_end.month
            or not _is_month_end(period.period_end)
        ):
            raise ReportSubmissionError("Executive summaries require one calendar month.")


def _supplier_scope(
    report_type: ReportType,
    value: uuid.UUID | str | None,
) -> uuid.UUID | None:
    if value is None:
        return None
    if report_type is not ReportType.ON_DEMAND:
        raise ReportSubmissionError("Supplier scope is available only for on-demand reports.")
    try:
        return value if isinstance(value, uuid.UUID) else uuid.UUID(value)
    except (ValueError, AttributeError) as exc:
        raise ReportSubmissionError("supplier_id must be a UUID.") from exc


def _is_month_end(value: date) -> bool:
    if value.month == 12:
        next_month = date(value.year + 1, 1, 1)
    else:
        next_month = date(value.year, value.month + 1, 1)
    return (next_month - date.resolution) == value


def _job_idempotency_key(submitted_by: str, idempotency_key: str) -> str:
    digest = hashlib.sha256(f"{submitted_by}\0{idempotency_key}".encode()).hexdigest()
    return f"sourcing-report:{digest}"


__all__ = ["ReportSubmissionError", "ReportSubmissionService"]
