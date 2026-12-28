"""Sourcing report submission, listing, detail, export, and validation routes."""

import uuid
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.core.correlation import get_correlation_id
from app.core.reporting import PublicationStatus, ReportingPeriod
from app.core.security import SourcingPermission, has_permission, require_permission
from app.core.security.identity import AuthenticatedIdentity
from app.modules.sourcing.api.dependencies import ServicesDependency
from app.modules.sourcing.api.report_projections import (
    report_detail_response,
    report_summary_response,
)
from app.modules.sourcing.reporting.projections import ReportProjectionError
from app.modules.sourcing.reporting.service import ReportSubmissionError
from app.modules.sourcing.reporting.store import (
    ReportDataUnavailable,
    ReportRefreshInProgress,
    ReportSnapshotIncomplete,
    ReportTransitionRejected,
)
from app.modules.sourcing.reporting.types import ReportType
from app.modules.sourcing.schemas.analytics import (
    ReportDetailResponse,
    ReportPageResponse,
    ReportSubmissionRequest,
    ReportSummaryResponse,
    ReportValidationRequest,
)
from app.modules.sourcing.services import SourcingServices

_READ_PERMISSION = require_permission(SourcingPermission.READ.value)
_REPORT_PERMISSION = require_permission(SourcingPermission.REPORT.value)
_MANAGE_PERMISSION = require_permission(SourcingPermission.MANAGE.value)


def build_reporting_router(get_services: ServicesDependency) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/reports",
        response_model=ReportSummaryResponse,
        summary="Submit a report generation job",
    )
    def submit_report(
        payload: ReportSubmissionRequest,
        request: Request,
        response: Response,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_REPORT_PERMISSION)],
    ) -> ReportSummaryResponse:
        period = ReportingPeriod(
            period_start=payload.period_start,
            period_end=payload.period_end,
            cadence=payload.report_type.cadence,
        )
        try:
            submitted = services.report_submission_service.submit_report(
                report_type=payload.report_type,
                period=period,
                submitted_by=identity.subject,
                idempotency_key=payload.idempotency_key,
                correlation_id=get_correlation_id(request),
                supplier_id=payload.supplier_id,
            )
        except ReportSubmissionError as exc:
            raise _error(422, "invalid_report_submission", str(exc)) from exc
        except ReportSnapshotIncomplete as exc:
            raise _error(
                409,
                "analytics_snapshot_incomplete",
                "Run a complete analytics refresh before submitting a report.",
            ) from exc
        except ReportRefreshInProgress as exc:
            raise _error(
                409,
                "analytics_refresh_in_progress",
                "A refresh is replacing the analytics snapshot; retry the submission.",
            ) from exc
        except ReportDataUnavailable as exc:
            raise _error(
                409,
                "analytics_data_unavailable",
                "No successful analytics refresh covers this period.",
            ) from exc

        response.headers["Location"] = f"/api/v1/sourcing/reports/{submitted.report_run.id}"
        response.status_code = status.HTTP_201_CREATED if submitted.created else status.HTTP_200_OK
        return report_summary_response(submitted.report_run, created=submitted.created)

    @router.get(
        "/reports",
        response_model=ReportPageResponse,
        summary="List report runs",
    )
    def list_reports(
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_READ_PERMISSION)],
        report_type: ReportType | None = None,
        publication_status: PublicationStatus | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> ReportPageResponse:
        include_drafts = has_permission(
            identity, SourcingPermission.REPORT.value
        ) or has_permission(identity, SourcingPermission.MANAGE.value)
        try:
            reports, total = services.report_run_store.list_reports(
                report_type=report_type,
                publication_status=publication_status,
                from_date=from_date,
                to_date=to_date,
                include_drafts=include_drafts,
                limit=limit,
                offset=offset,
            )
        except ValueError as exc:
            raise _error(422, "invalid_report_query", str(exc)) from exc
        return ReportPageResponse(
            items=[report_summary_response(report) for report in reports],
            total=total,
            limit=limit,
            offset=offset,
        )

    @router.get(
        "/reports/{report_id}",
        response_model=ReportDetailResponse,
        summary="Read a report run and its snapshot",
    )
    def get_report(
        report_id: uuid.UUID,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_READ_PERMISSION)],
    ) -> ReportDetailResponse:
        report = services.report_run_store.get(report_id)
        if report is None or _hidden_draft(report.publication_status, identity):
            raise _report_not_found()
        return report_detail_response(report)

    @router.get(
        "/reports/{report_id}/export",
        summary="Export a stored report snapshot",
        response_class=Response,
    )
    def export_report(
        report_id: uuid.UUID,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_READ_PERMISSION)],
        export_format: Literal["json", "csv"] = Query(default="json", alias="format"),
    ) -> Response:
        report = services.report_run_store.get(report_id)
        if report is None or _hidden_draft(report.publication_status, identity):
            raise _report_not_found()
        try:
            if export_format == "json":
                content = services.report_projection_service.to_json(report)
                media_type = "application/json"
            else:
                content = services.report_projection_service.to_csv(report)
                media_type = "text/csv; charset=utf-8"
        except ReportProjectionError as exc:
            raise _error(409, "report_export_unavailable", str(exc)) from exc
        return Response(
            content=content,
            media_type=media_type,
            headers={
                "Content-Disposition": (
                    f'attachment; filename="report-{report.id}.{export_format}"'
                )
            },
        )

    @router.post(
        "/reports/{report_id}/validate",
        response_model=ReportDetailResponse,
        summary="Validate or publish an executive report",
    )
    def validate_report(
        report_id: uuid.UUID,
        payload: ReportValidationRequest,
        request: Request,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_MANAGE_PERMISSION)],
    ) -> ReportDetailResponse:
        # M5 D-07.2: narrative-attached executive validation also requires
        # sourcing.approve; narrative-free path stays on sourcing.manage.
        if services.narrative_store.has_any(report_id) and not has_permission(
            identity, SourcingPermission.APPROVE.value
        ):
            raise _error(
                403,
                "sourcing_approve_required",
                "Narrative-attached executive validation requires sourcing.approve.",
            )
        try:
            report = services.publication_service.validate_executive_report(
                report_id,
                validated_by=identity.subject,
                target_status=PublicationStatus(payload.target_status.value),
                notes=payload.notes,
                correlation_id=get_correlation_id(request),
            )
        except ReportTransitionRejected as exc:
            raise _error(409, "report_validation_conflict", str(exc)) from exc
        return report_detail_response(report)

    return router


def _hidden_draft(status_value: PublicationStatus, identity: AuthenticatedIdentity) -> bool:
    return status_value is PublicationStatus.DRAFT and not (
        has_permission(identity, SourcingPermission.REPORT.value)
        or has_permission(identity, SourcingPermission.MANAGE.value)
    )


def _report_not_found() -> HTTPException:
    return _error(404, "report_not_found", "Report not found.")


def _error(code_status: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=code_status,
        detail={"code": code, "message": message},
    )


__all__ = ["build_reporting_router"]
