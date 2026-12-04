"""HTTP response projection helpers for report runs."""

from app.modules.sourcing.reporting.types import ReportRun
from app.modules.sourcing.schemas.analytics import ReportDetailResponse, ReportSummaryResponse


def report_summary_response(
    report: ReportRun,
    *,
    created: bool | None = None,
) -> ReportSummaryResponse:
    """Project report metadata without exposing snapshots on collection/submission responses."""
    return ReportSummaryResponse(
        report_id=report.id,
        job_id=report.job_id,
        report_type=report.report_type,
        period_start=report.period.period_start,
        period_end=report.period.period_end,
        supplier_id=report.supplier_id,
        revision_number=report.revision_number,
        generation_status=report.generation_status.value,
        publication_status=report.publication_status,
        analytics_refresh_run_id=report.data_snapshot.snapshot_id,
        data_cutoff_at=report.data_snapshot.data_cutoff_at,
        kpi_catalog_version=report.data_snapshot.kpi_catalog_version,
        sla_catalog_version=report.data_snapshot.sla_catalog_version,
        duration_ms=report.duration_ms,
        created_at=report.created_at,
        completed_at=report.completed_at,
        correlation_id=report.correlation_id,
        validation_correlation_id=report.validation_correlation_id,
        created=created,
    )


def report_detail_response(report: ReportRun) -> ReportDetailResponse:
    """Project a report with its stored immutable snapshot."""
    summary = report_summary_response(report)
    return ReportDetailResponse(
        **summary.model_dump(exclude={"created"}),
        kpi_snapshot=report.kpi_snapshot,
        risk_summary=report.risk_summary,
        evidence_refs=report.evidence_refs,
        narrative=report.narrative,
        validated_by=report.validated_by,
        validated_at=report.validated_at,
        validation_notes=report.validation_notes,
        error_code=report.error_code,
        error_message=report.error_message,
    )
