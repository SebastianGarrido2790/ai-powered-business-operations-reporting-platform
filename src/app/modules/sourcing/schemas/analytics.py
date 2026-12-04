"""Pydantic request and response models for Sourcing analytics and reports."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.reporting import PublicationStatus, ReportCadence
from app.modules.sourcing.reporting.types import ReportType


class PeriodKind(StrEnum):
    MONTH = "MONTH"
    CUMULATIVE = "CUMULATIVE"


class ReportValidationTarget(StrEnum):
    VALIDATED = PublicationStatus.VALIDATED.value
    PUBLISHED = PublicationStatus.PUBLISHED.value


class AnalyticsKpiResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    refresh_run_id: uuid.UUID
    data_cutoff_at: datetime
    period_kind: PeriodKind
    period_start: date
    period_end: date
    kpi_code: str
    kpi_catalog_version: str
    supplier_id: uuid.UUID | None
    origin_source_id: str | None
    supplier_name: str | None
    currency: str | None
    value: Decimal | None
    numerator: Decimal | None
    denominator: Decimal | None
    eligible_count: int
    excluded_unmeasurable_count: int
    unlinked_count: int
    warning_included_count: int
    evidence_entity_ids: list[uuid.UUID]
    evidence_truncated: bool


class AnalyticsKpiPageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AnalyticsKpiResponse]
    total: int
    limit: int
    offset: int


class SupplierPerformanceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    refresh_run_id: uuid.UUID
    data_cutoff_at: datetime
    period_kind: PeriodKind
    period_start: date
    period_end: date
    supplier_id: uuid.UUID
    origin_source_id: str | None
    supplier_name: str | None
    otd_rate: Decimal | None
    average_lead_time_days: Decimal | None
    average_delay_days: Decimal | None
    average_quote_response_days: Decimal | None
    spend_by_currency: dict[str, str]
    sla_applicable_case_count: int
    sla_compliant_case_count: int
    sla_breach_case_count: int
    sla_unmeasurable_case_count: int
    sla_not_applicable_case_count: int
    kpi_catalog_version: str
    sla_catalog_version: str
    sla_config_hash: str


class SupplierPerformancePageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SupplierPerformanceResponse]
    total: int
    limit: int
    offset: int


class AnalyticsFreshnessResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_run_id: uuid.UUID
    job_id: uuid.UUID
    data_cutoff_at: datetime
    source_ingestion_watermark: datetime | None
    kpi_catalog_version: str
    sla_catalog_version: str
    sla_config_hash: str
    started_at: datetime
    completed_at: datetime | None
    duration_ms: int | None
    row_counts: dict[str, int] | None


class AnalyticsRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=255)
    data_cutoff_at: datetime | None = None

    @model_validator(mode="after")
    def cutoff_must_be_timezone_aware(self) -> AnalyticsRefreshRequest:
        if self.data_cutoff_at is not None and (
            self.data_cutoff_at.tzinfo is None or self.data_cutoff_at.utcoffset() is None
        ):
            raise ValueError("data_cutoff_at must include a timezone.")
        return self


class AnalyticsRefreshResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID
    job_status: str
    created: bool
    data_cutoff_at: datetime | None
    correlation_id: str | None


class ReportSubmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_type: ReportType
    period_start: date
    period_end: date
    idempotency_key: str = Field(min_length=1, max_length=255)
    supplier_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def validate_scope_and_period(self) -> ReportSubmissionRequest:
        if self.period_end < self.period_start:
            raise ValueError("period_end must not precede period_start.")
        if self.supplier_id is not None and self.report_type is not ReportType.ON_DEMAND:
            raise ValueError("supplier_id is only valid for on_demand reports.")
        return self


class ReportSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    report_id: uuid.UUID
    job_id: uuid.UUID
    report_type: ReportType
    period_start: date
    period_end: date
    supplier_id: uuid.UUID | None
    revision_number: int
    generation_status: str
    publication_status: PublicationStatus
    analytics_refresh_run_id: uuid.UUID
    data_cutoff_at: datetime
    kpi_catalog_version: str
    sla_catalog_version: str | None
    duration_ms: int | None
    created_at: datetime
    completed_at: datetime | None
    correlation_id: str | None
    validation_correlation_id: str | None
    created: bool | None = None


class ReportDetailResponse(ReportSummaryResponse):
    kpi_snapshot: dict[str, Any] | None
    risk_summary: dict[str, Any] | None
    evidence_refs: dict[str, Any] | None
    narrative: dict[str, Any] | None
    validated_by: str | None
    validated_at: datetime | None
    validation_notes: str | None
    error_code: str | None
    error_message: str | None


class ReportPageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ReportSummaryResponse]
    total: int
    limit: int
    offset: int


class ReportValidationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_status: ReportValidationTarget
    notes: str | None = Field(default=None, max_length=4000)


def report_period_cadence(report_type: ReportType) -> ReportCadence:
    return report_type.cadence
