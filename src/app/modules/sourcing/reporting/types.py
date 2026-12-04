"""Sourcing report contracts and persisted run value objects."""

from __future__ import annotations

import calendar
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from app.core.reporting import (
    DataSnapshotRef,
    PublicationStatus,
    ReportCadence,
    ReportingPeriod,
)


class ReportType(StrEnum):
    """Closed Stage 4 set of Sourcing report types."""

    DAILY_OPERATIONAL_DIGEST = "daily_operational_digest"
    WEEKLY_SUPPLIER_PERFORMANCE = "weekly_supplier_performance"
    MONTHLY_EXECUTIVE_SUMMARY = "monthly_executive_summary"
    ON_DEMAND = "on_demand"

    @property
    def cadence(self) -> ReportCadence:
        if self is ReportType.DAILY_OPERATIONAL_DIGEST:
            return ReportCadence.DAILY
        if self is ReportType.WEEKLY_SUPPLIER_PERFORMANCE:
            return ReportCadence.WEEKLY
        if self is ReportType.MONTHLY_EXECUTIVE_SUMMARY:
            return ReportCadence.MONTHLY
        return ReportCadence.ON_DEMAND


class ReportGenerationStatus(StrEnum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class ReportRun:
    """Detached report-run record."""

    id: uuid.UUID
    job_id: uuid.UUID
    report_type: ReportType
    period: ReportingPeriod
    supplier_id: uuid.UUID | None
    data_snapshot: DataSnapshotRef
    revision_number: int
    idempotency_key: str
    submitted_by: str
    correlation_id: str | None
    kpi_snapshot: dict[str, Any] | None
    risk_summary: dict[str, Any] | None
    evidence_refs: dict[str, Any] | None
    narrative: dict[str, Any] | None
    generation_status: ReportGenerationStatus
    publication_status: PublicationStatus
    validated_by: str | None
    validated_at: datetime | None
    validation_correlation_id: str | None
    validation_notes: str | None
    error_code: str | None
    error_message: str | None
    started_at: datetime
    completed_at: datetime | None
    duration_ms: int | None
    created_at: datetime
    updated_at: datetime

    @property
    def snapshot_id(self) -> uuid.UUID:
        """Return the referenced analytics refresh identifier."""
        return self.data_snapshot.snapshot_id


@dataclass(frozen=True)
class ReportSubmissionResult:
    """Report run and whether this call created a new job."""

    report_run: ReportRun
    created: bool


def month_aligned(period: ReportingPeriod) -> bool:
    """Return whether the period starts and ends on calendar month boundaries."""
    end = period.period_end
    return period.period_start.day == 1 and end.day == calendar.monthrange(end.year, end.month)[1]
