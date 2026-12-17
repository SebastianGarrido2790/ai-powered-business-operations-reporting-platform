"""Anomaly detection submission and signal read routes.

Governed by:
- SDD 003 FR-AP-18..24 / plan §1.5-1.6: permission-enforced submission and
  bounded, filtered, deterministically ordered signal reads.
- INV-016: sanitized errors and no raw payloads, secrets, or stack traces.
"""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import ValidationError

from app.core.correlation import get_correlation_id
from app.core.security import SourcingPermission, require_permission
from app.core.security.identity import AuthenticatedIdentity
from app.modules.sourcing.anomaly_runtime.read_store import AnomalyReadError
from app.modules.sourcing.anomaly_runtime.submission import (
    AnomalyDetectionSubmissionError,
)
from app.modules.sourcing.api.dependencies import ServicesDependency
from app.modules.sourcing.api.pagination import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    PageParams,
    split_page,
)
from app.modules.sourcing.schemas.anomaly import (
    AnomalyDetectionRequest,
    AnomalyDetectionResponse,
    AnomalySignalPageResponse,
    AnomalySignalResponse,
)
from app.modules.sourcing.services import SourcingServices

_READ_PERMISSION = require_permission(SourcingPermission.READ.value)
_REPORT_PERMISSION = require_permission(SourcingPermission.REPORT.value)

_USE_CASES = frozenset({"price_deviation", "lead_time", "response_time"})
_SEVERITIES = frozenset({"HIGH", "MEDIUM", "LOW", "NONE"})
_CLASSIFICATIONS = frozenset({"ANOMALY", "NORMAL", "INSUFFICIENT_DATA"})


def build_anomaly_router(get_services: ServicesDependency) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/anomaly-detections",
        response_model=AnomalyDetectionResponse,
        summary="Submit an asynchronous anomaly detection job",
    )
    async def submit_anomaly_detection(
        request: Request,
        response: Response,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_REPORT_PERMISSION)],
    ) -> AnomalyDetectionResponse:
        payload = await _parse_submission(request)
        try:
            job, created = services.anomaly_detection_submission_service.submit(
                submitted_by=identity.subject,
                idempotency_key=payload.idempotency_key,
                detection_period=payload.detection_period,
                correlation_id=get_correlation_id(request),
            )
        except AnomalyDetectionSubmissionError as exc:
            raise _bad_submission(str(exc)) from exc

        period = _job_detection_period(job.payload)
        if period is None:
            raise _error(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                "internal_error",
                "An internal server error occurred.",
            )
        response.headers["Location"] = (
            "/api/v1/sourcing/anomaly-signals"
            f"?period_from={period.isoformat()}&period_to={period.isoformat()}"
        )
        response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return AnomalyDetectionResponse(
            job_id=job.id,
            job_status=job.status,
            created=created,
            detection_period=period,
            correlation_id=job.correlation_id,
        )

    @router.get(
        "/anomaly-signals",
        response_model=AnomalySignalPageResponse,
        summary="List persisted anomaly signals",
        dependencies=[Depends(_READ_PERMISSION)],
    )
    def list_anomaly_signals(
        services: Annotated[SourcingServices, Depends(get_services)],
        use_case: str | None = None,
        supplier_id: str | None = None,
        severity: str | None = None,
        classification: str | None = None,
        period_from: str | None = None,
        period_to: str | None = None,
        limit: str | None = None,
        offset: str | None = None,
    ) -> AnomalySignalPageResponse:
        params = _page_params(limit, offset)
        resolved_use_case = _validated_choice(use_case, _USE_CASES, "use_case")
        resolved_severity = _validated_choice(severity, _SEVERITIES, "severity")
        resolved_classification = _validated_choice(
            classification, _CLASSIFICATIONS, "classification"
        )
        resolved_supplier = _validated_uuid(supplier_id)
        resolved_from = _validated_period(period_from, "period_from")
        resolved_to = _validated_period(period_to, "period_to")
        if resolved_from is not None and resolved_to is not None and resolved_to < resolved_from:
            raise _bad_query("period_to must not precede period_from.")
        try:
            rows = services.anomaly_read_store.list_signals(
                use_case=resolved_use_case,
                supplier_id=resolved_supplier,
                severity=resolved_severity,
                classification=resolved_classification,
                period_from=resolved_from,
                period_to=resolved_to,
                limit=params.fetch_limit,
                offset=params.offset,
            )
        except AnomalyReadError as exc:
            raise _bad_query(str(exc)) from exc
        items, has_more = split_page(rows, params)
        return AnomalySignalPageResponse(
            items=[AnomalySignalResponse.model_validate(item) for item in items],
            limit=params.limit,
            offset=params.offset,
            has_more=has_more,
        )

    return router


async def _parse_submission(request: Request) -> AnomalyDetectionRequest:
    try:
        raw = await request.json()
    except Exception as exc:
        raise _bad_submission("Request body must be a JSON object.") from exc
    if not isinstance(raw, dict):
        raise _bad_submission("Request body must be a JSON object.")
    try:
        return AnomalyDetectionRequest.model_validate(raw)
    except ValidationError as exc:
        raise _bad_submission("Anomaly detection submission is invalid.") from exc


def _page_params(limit: str | None, offset: str | None) -> PageParams:
    resolved_limit = DEFAULT_LIMIT if limit is None else _parse_int(limit, "limit")
    resolved_offset = 0 if offset is None else _parse_int(offset, "offset")
    if resolved_limit < 1 or resolved_limit > MAX_LIMIT:
        raise _bad_query(f"limit must be between 1 and {MAX_LIMIT}.")
    if resolved_offset < 0:
        raise _bad_query("offset must be non-negative.")
    return PageParams(limit=resolved_limit, offset=resolved_offset)


def _parse_int(value: str, field: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise _bad_query(f"{field} must be an integer.") from exc


def _validated_choice(value: str | None, allowed: frozenset[str], field: str) -> str | None:
    if value is None:
        return None
    if value not in allowed:
        raise _bad_query(f"{field} is not a supported value.")
    return value


def _validated_uuid(value: str | None) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise _bad_query("supplier_id must be a UUID.") from exc


def _validated_period(value: str | None, field: str) -> date | None:
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise _bad_query(f"{field} must be a first-day month date.") from exc
    if parsed.day != 1 or parsed.isoformat() != value:
        raise _bad_query(f"{field} must be the first day of a calendar month.")
    return parsed


def _job_detection_period(payload: dict[str, object]) -> date | None:
    raw = payload.get("detection_period")
    if not isinstance(raw, str):
        return None
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.day == 1 else None


def _bad_submission(message: str) -> HTTPException:
    return _error(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "invalid_anomaly_submission",
        message,
    )


def _bad_query(message: str) -> HTTPException:
    return _error(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "invalid_anomaly_query",
        message,
    )


def _error(code_status: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=code_status,
        detail={"code": code, "message": message},
    )


__all__ = ["build_anomaly_router"]
