"""Sourcing KPI, scorecard, freshness, and asynchronous refresh routes."""

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.core.correlation import get_correlation_id
from app.core.security import SourcingPermission, require_permission
from app.core.security.identity import AuthenticatedIdentity
from app.modules.sourcing.analytics.read_store import AnalyticsSnapshotUnavailable
from app.modules.sourcing.analytics.submission import AnalyticsRefreshSubmissionError
from app.modules.sourcing.api.dependencies import ServicesDependency
from app.modules.sourcing.kpi.catalog import KpiCode
from app.modules.sourcing.schemas.analytics import (
    AnalyticsFreshnessResponse,
    AnalyticsKpiPageResponse,
    AnalyticsKpiResponse,
    AnalyticsRefreshRequest,
    AnalyticsRefreshResponse,
    PeriodKind,
    SupplierPerformancePageResponse,
    SupplierPerformanceResponse,
)
from app.modules.sourcing.services import SourcingServices

_READ_PERMISSION = require_permission(SourcingPermission.READ.value)
_REPORT_PERMISSION = require_permission(SourcingPermission.REPORT.value)


def build_analytics_router(get_services: ServicesDependency) -> APIRouter:
    router = APIRouter()

    @router.get(
        "/kpis",
        response_model=AnalyticsKpiPageResponse,
        summary="List analytical KPI results",
        dependencies=[Depends(_READ_PERMISSION)],
    )
    def list_kpis(
        services: Annotated[SourcingServices, Depends(get_services)],
        period_kind: PeriodKind = PeriodKind.CUMULATIVE,
        period_start: date | None = None,
        period_end: date | None = None,
        kpi_code: KpiCode | None = None,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> AnalyticsKpiPageResponse:
        try:
            page = services.analytics_store.list_kpis(
                period_kind=period_kind.value,
                period_start=period_start,
                period_end=period_end,
                kpi_code=None if kpi_code is None else kpi_code.value,
                limit=limit,
                offset=offset,
            )
        except AnalyticsSnapshotUnavailable as exc:
            raise _snapshot_unavailable() from exc
        except ValueError as exc:
            raise _bad_query(str(exc)) from exc
        return AnalyticsKpiPageResponse(
            items=[AnalyticsKpiResponse.model_validate(item) for item in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )

    @router.get(
        "/kpis/suppliers",
        response_model=SupplierPerformancePageResponse,
        summary="List supplier performance scorecards",
        dependencies=[Depends(_READ_PERMISSION)],
    )
    def list_supplier_scorecards(
        services: Annotated[SourcingServices, Depends(get_services)],
        supplier_id: uuid.UUID | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> SupplierPerformancePageResponse:
        try:
            page = services.analytics_store.list_supplier_performance(
                supplier_id=supplier_id,
                period_start=period_start,
                period_end=period_end,
                limit=limit,
                offset=offset,
            )
        except AnalyticsSnapshotUnavailable as exc:
            raise _snapshot_unavailable() from exc
        except ValueError as exc:
            raise _bad_query(str(exc)) from exc
        return SupplierPerformancePageResponse(
            items=[SupplierPerformanceResponse.model_validate(item) for item in page.items],
            total=page.total,
            limit=page.limit,
            offset=page.offset,
        )

    @router.get(
        "/analytics/freshness",
        response_model=AnalyticsFreshnessResponse,
        summary="Read analytical refresh freshness",
        dependencies=[Depends(_READ_PERMISSION)],
    )
    def read_freshness(
        services: Annotated[SourcingServices, Depends(get_services)],
    ) -> AnalyticsFreshnessResponse:
        try:
            freshness = services.analytics_store.freshness()
        except AnalyticsSnapshotUnavailable as exc:
            raise _snapshot_unavailable() from exc
        if freshness is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "code": "analytics_freshness_unavailable",
                    "message": "No successful analytics refresh is available.",
                },
            )
        return AnalyticsFreshnessResponse.model_validate(freshness)

    @router.post(
        "/analytics/refresh",
        response_model=AnalyticsRefreshResponse,
        summary="Submit an asynchronous analytics refresh",
    )
    def submit_refresh(
        payload: AnalyticsRefreshRequest,
        request: Request,
        response: Response,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_REPORT_PERMISSION)],
    ) -> AnalyticsRefreshResponse:
        try:
            job, created = services.analytics_refresh_submission_service.submit(
                submitted_by=identity.subject,
                idempotency_key=payload.idempotency_key,
                data_cutoff_at=payload.data_cutoff_at,
                correlation_id=get_correlation_id(request),
            )
        except AnalyticsRefreshSubmissionError as exc:
            raise _bad_query(str(exc)) from exc

        response.headers["Location"] = "/api/v1/sourcing/analytics/freshness"
        response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return AnalyticsRefreshResponse(
            job_id=job.id,
            job_status=job.status,
            created=created,
            data_cutoff_at=_job_data_cutoff(job.payload),
            correlation_id=job.correlation_id,
        )

    return router


def _bad_query(message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail={"code": "invalid_analytics_query", "message": message},
    )


def _snapshot_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail={
            "code": "analytics_snapshot_unavailable",
            "message": "A stable successful analytics snapshot is not available.",
        },
    )


def _job_data_cutoff(payload: dict[str, object]) -> datetime | None:
    raw = payload.get("data_cutoff_at")
    if not isinstance(raw, str):
        return None
    try:
        value = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return value if value.tzinfo is not None and value.utcoffset() is not None else None


__all__ = ["build_analytics_router"]
