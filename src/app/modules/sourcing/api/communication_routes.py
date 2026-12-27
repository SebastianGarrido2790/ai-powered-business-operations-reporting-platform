"""Supplier communication submission, read, and human-review routes (FR-CI-01/08/09)."""

import uuid
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from app.core.correlation import get_correlation_id
from app.core.security import SourcingPermission, require_permission
from app.core.security.identity import AuthenticatedIdentity
from app.modules.sourcing.api.dependencies import ServicesDependency
from app.modules.sourcing.communications.schemas import (
    AssessmentResponse,
    MessageDetailResponse,
    MessageResponse,
    MessageSubmissionRequest,
    ReviewRequest,
)
from app.modules.sourcing.communications.store import (
    AssessmentNotFoundError,
    MessageConflictError,
    ReviewTransitionError,
)
from app.modules.sourcing.services import SourcingServices

_INGEST = require_permission(SourcingPermission.INGEST.value)
_READ_COMMS = require_permission(SourcingPermission.REPORT.value)
_APPROVE = require_permission(SourcingPermission.APPROVE.value)


def _message_response(row: Any, job_id: uuid.UUID | None = None) -> MessageResponse:
    return MessageResponse(
        message_id=row["message_id"],
        job_id=job_id,
        source_id=row["source_id"],
        external_message_id=row["external_message_id"],
        sender_identifier=row.get("sender_identifier"),
        subject=row.get("subject"),
        body=row["body"],
        data_origin=row["data_origin"],
        submitted_by=row["submitted_by"],
        received_at=row["received_at"],
        created_at=row["created_at"],
    )


def _assessment_response(row: Any) -> AssessmentResponse:
    confidence = row.get("advisory_confidence")
    return AssessmentResponse(
        assessment_id=row["assessment_id"],
        message_id=row["message_id"],
        job_id=row["job_id"],
        llm_execution_id=row.get("llm_execution_id"),
        intent=row["intent"],
        suggested_urgency=row["suggested_urgency"],
        advisory_confidence=Decimal(str(confidence)) if confidence is not None else None,
        extracted_fields=dict(row["extracted_fields"]),
        evidence_spans=list(row["evidence_spans"]),
        entity_resolution=dict(row["entity_resolution"]),
        validation_checks=dict(row["validation_checks"]),
        requires_review=bool(row["requires_review"]),
        review_reasons=list(row["review_reasons"]),
        review_status=row["review_status"],
        reviewed_by=row.get("reviewed_by"),
        reviewed_at=row.get("reviewed_at"),
        review_notes=row.get("review_notes"),
        corrected_payload=dict(row["corrected_payload"]) if row.get("corrected_payload") else None,
        created_at=row["created_at"],
    )


def _error(code: int, kind: str, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail={"code": kind, "message": message})


def build_communication_router(get_services: ServicesDependency) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/messages",
        response_model=MessageResponse,
        summary="Submit a supplier communication for AI processing",
    )
    def submit_message(
        payload: MessageSubmissionRequest,
        request: Request,
        response: Response,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_INGEST)],
    ) -> MessageResponse:
        try:
            row, job, created = services.communication_store.submit(
                source_id=payload.source_id,
                external_message_id=payload.external_message_id,
                body=payload.body,
                subject=payload.subject,
                sender_identifier=payload.sender_identifier,
                received_at=payload.received_at,
                data_origin=payload.data_origin,
                submitted_by=identity.subject,
                correlation_id=get_correlation_id(request),
            )
        except MessageConflictError as exc:
            raise _error(
                409,
                "message_content_conflict",
                "external_message_id exists with different content.",
            ) from exc
        response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        response.headers["Location"] = f"/api/v1/sourcing/messages/{row['message_id']}"
        return _message_response(row, job.id if job is not None else None)

    @router.get(
        "/messages",
        summary="List supplier communications (restricted: executive_viewer denied)",
    )
    def list_messages(
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_READ_COMMS)],
        limit: int = Query(default=50, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
    ) -> dict[str, Any]:
        rows, total = services.communication_store.list_messages(limit=limit, offset=offset)
        return {
            "items": [_message_response(row).model_dump(mode="json") for row in rows],
            "total": total,
        }

    @router.get(
        "/messages/{message_id}",
        response_model=MessageDetailResponse,
        summary="Get a supplier communication with its AI assessments",
    )
    def get_message(
        message_id: uuid.UUID,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_READ_COMMS)],
    ) -> MessageDetailResponse:
        row = services.communication_store.get_message(message_id)
        if row is None:
            raise _error(404, "message_not_found", f"Message '{message_id}' not found.")
        assessments = services.communication_store.list_assessments(message_id)
        return MessageDetailResponse(
            message=_message_response(row),
            assessments=[_assessment_response(item) for item in assessments],
        )

    @router.post(
        "/messages/{message_id}/assessments/{assessment_id}/review",
        response_model=AssessmentResponse,
        summary="Record a human review decision (sourcing.approve)",
    )
    def review_assessment(
        message_id: uuid.UUID,
        assessment_id: uuid.UUID,
        payload: ReviewRequest,
        request: Request,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_APPROVE)],
    ) -> AssessmentResponse:
        try:
            row = services.communication_store.apply_review(
                message_id=message_id,
                assessment_id=assessment_id,
                action=payload.action,
                reviewed_by=identity.subject,
                correlation_id=get_correlation_id(request),
                notes=payload.notes,
                corrected_payload=payload.corrected_payload,
            )
        except AssessmentNotFoundError as exc:
            raise _error(404, "assessment_not_found", "Assessment not found.") from exc
        except ReviewTransitionError as exc:
            raise _error(409, "review_transition_invalid", str(exc)) from exc
        return _assessment_response(row)

    return router


__all__ = ["build_communication_router"]
