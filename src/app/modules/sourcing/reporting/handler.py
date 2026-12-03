"""Asynchronous report generation worker handler."""

from __future__ import annotations

import time
import uuid
from typing import Any, Final

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.core.logging import get_logger
from app.core.persistence.job_store import JobClaim
from app.core.reporting import PublicationStatus
from app.modules.sourcing.kpi import KpiContractError
from app.workers.dispatcher import PermanentJobError, TransientJobError

from .builder import ReportSnapshotBuilder
from .store import (
    ReportDataUnavailable,
    ReportNotFound,
    ReportRefreshInProgress,
    ReportRunStore,
    ReportSnapshotIncomplete,
)
from .types import ReportGenerationStatus, ReportRun, ReportType

logger = get_logger("app.modules.sourcing.reporting.handler")

_JOB_TYPE: Final[str] = "sourcing.report_generation"
_ERROR_PAYLOAD: Final[str] = "REPORT_PAYLOAD_INVALID"
_ERROR_MISSING: Final[str] = "REPORT_RUN_NOT_FOUND"
_ERROR_INCOMPLETE: Final[str] = "REPORT_ANALYTICS_SNAPSHOT_INCOMPLETE"
_ERROR_DATA: Final[str] = "REPORT_ANALYTICS_DATA_UNAVAILABLE"
_ERROR_CONTRACT: Final[str] = "REPORT_ANALYTICS_CONTRACT"
_ERROR_BUDGET: Final[str] = "REPORT_GENERATION_BUDGET_EXCEEDED"
_ERROR_DATABASE: Final[str] = "REPORT_DATABASE_UNAVAILABLE"
_ERROR_INTERNAL: Final[str] = "REPORT_GENERATION_FAILED"


class ReportBudgetExceeded(Exception):
    """Report generation exceeded its configured wall-clock budget."""


class _Budget:
    def __init__(self, seconds: int) -> None:
        self._deadline = time.monotonic() + seconds

    def check(self) -> None:
        if time.monotonic() > self._deadline:
            raise ReportBudgetExceeded


class ReportGenerationHandler:
    """Build and commit a report snapshot from the analytics refresh it records."""

    def __init__(
        self,
        *,
        engine: Engine,
        store: ReportRunStore,
        builder: ReportSnapshotBuilder,
        budget_seconds: int = 120,
    ) -> None:
        self._engine = engine
        self._store = store
        self._builder = builder
        self._budget_seconds = budget_seconds

    def __call__(self, claim: JobClaim) -> dict[str, Any]:
        if claim.job_type != _JOB_TYPE:
            raise PermanentJobError(_ERROR_PAYLOAD)
        report_id = _payload_report_id(claim.payload)
        report = self._store.get_by_job_id(claim.job_id)
        if report is None:
            raise PermanentJobError(_ERROR_MISSING)
        if report.id != report_id or not _payload_matches(claim.payload, report):
            raise PermanentJobError(_ERROR_PAYLOAD)
        if report.generation_status is ReportGenerationStatus.COMPLETED:
            return self._store.summary(report)
        if report.generation_status is ReportGenerationStatus.FAILED:
            raise PermanentJobError(report.error_code or _ERROR_INTERNAL)

        started = time.monotonic()
        budget = _Budget(self._budget_seconds)
        try:
            with self._engine.connect().execution_options(
                isolation_level="REPEATABLE READ"
            ) as connection:
                with connection.begin():
                    timeout_ms = max(1_000, (self._budget_seconds - 5) * 1_000)
                    connection.execute(
                        sa.text("SELECT set_config('statement_timeout', :timeout, true)"),
                        {"timeout": f"{timeout_ms}ms"},
                    )
                    if not self._store.try_generation_lock(connection, report_id):
                        raise TransientJobError("REPORT_GENERATION_ALREADY_RUNNING")

                    current = self._store.by_job_id(connection, claim.job_id)
                    if current is None:
                        raise ReportNotFound(_ERROR_MISSING)
                    if current.generation_status is ReportGenerationStatus.COMPLETED:
                        return self._store.summary(current)
                    if current.generation_status is ReportGenerationStatus.FAILED:
                        raise PermanentJobError(current.error_code or _ERROR_INTERNAL)

                    generated = self._builder.build(
                        connection,
                        current,
                        budget_check=budget.check,
                    )
                    budget.check()
                    publication = (
                        "DRAFT"
                        if current.report_type is ReportType.MONTHLY_EXECUTIVE_SUMMARY
                        else "PUBLISHED"
                    )
                    completed = self._store.complete_on_connection(
                        connection,
                        current.id,
                        analytics_refresh_run_id=generated.data_snapshot.snapshot_id,
                        data_cutoff_at=generated.data_snapshot.data_cutoff_at,
                        kpi_catalog_version=generated.data_snapshot.kpi_catalog_version,
                        sla_catalog_version=generated.data_snapshot.sla_catalog_version,
                        kpi_snapshot=generated.kpi_snapshot,
                        risk_summary=generated.risk_summary,
                        evidence_refs=generated.evidence_refs,
                        publication_status=PublicationStatus(publication),
                        duration_ms=int((time.monotonic() - started) * 1000),
                    )
            summary = self._store.summary(completed)
        except TransientJobError:
            raise
        except ReportSnapshotIncomplete as exc:
            return self._fail_permanent(report_id, _ERROR_INCOMPLETE, exc, started)
        except ReportRefreshInProgress as exc:
            raise TransientJobError("REPORT_ANALYTICS_REFRESH_IN_PROGRESS") from exc
        except ReportDataUnavailable as exc:
            return self._fail_permanent(report_id, _ERROR_DATA, exc, started)
        except KpiContractError as exc:
            return self._fail_permanent(report_id, _ERROR_CONTRACT, exc, started)
        except ReportBudgetExceeded as exc:
            self._record_retryable_failure(
                report_id,
                _ERROR_BUDGET,
                started,
                final_attempt=claim.attempt_number >= claim.max_attempts,
            )
            raise TransientJobError(_ERROR_BUDGET) from exc
        except SQLAlchemyError as exc:
            self._record_retryable_failure(
                report_id,
                _ERROR_DATABASE,
                started,
                final_attempt=claim.attempt_number >= claim.max_attempts,
            )
            raise TransientJobError(_ERROR_DATABASE) from exc
        except PermanentJobError:
            raise
        except Exception as exc:  # defensive worker boundary; details stay in server logs
            logger.exception("report_generation_failed", report_id=str(report_id))
            return self._fail_permanent(report_id, _ERROR_INTERNAL, exc, started)

        logger.info(
            "report_generation_completed",
            report_id=str(report_id),
            job_id=str(claim.job_id),
            report_type=report.report_type.value,
            publication_status=summary["publication_status"],
        )
        return summary

    def _fail_permanent(
        self,
        report_id: uuid.UUID,
        code: str,
        error: Exception,
        started: float,
    ) -> dict[str, Any]:
        self._store.record_failure(
            report_id,
            error_code=code,
            error_message="Report generation failed; details are available in server diagnostics.",
            terminal=True,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        raise PermanentJobError(code) from error

    def _record_retryable_failure(
        self,
        report_id: uuid.UUID,
        code: str,
        started: float,
        *,
        final_attempt: bool,
    ) -> None:
        self._store.record_failure(
            report_id,
            error_code=code,
            error_message="Report generation will be retried."
            if not final_attempt
            else "Report generation exhausted its retry attempts.",
            terminal=final_attempt,
            duration_ms=int((time.monotonic() - started) * 1000),
        )


def _payload_report_id(payload: object) -> uuid.UUID:
    if not isinstance(payload, dict):
        raise PermanentJobError(_ERROR_PAYLOAD)
    raw = payload.get("report_run_id")
    if not isinstance(raw, str):
        raise PermanentJobError(_ERROR_PAYLOAD)
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise PermanentJobError(_ERROR_PAYLOAD) from exc


def _payload_matches(payload: object, report: ReportRun) -> bool:
    if not isinstance(payload, dict):
        return False
    expected = {
        "report_type": report.report_type.value,
        "period_start": report.period.period_start.isoformat(),
        "period_end": report.period.period_end.isoformat(),
        "supplier_id": None if report.supplier_id is None else str(report.supplier_id),
    }
    return all(payload.get(key) == value for key, value in expected.items())


__all__ = ["ReportBudgetExceeded", "ReportGenerationHandler"]
