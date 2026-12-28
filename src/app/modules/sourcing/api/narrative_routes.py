"""Report narrative submit/read/review routes (SDD 004 FR-RN-06/08/09)."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.core.correlation import get_correlation_id
from app.core.security import SourcingPermission, has_permission, require_permission
from app.core.security.identity import AuthenticatedIdentity
from app.modules.sourcing.api.dependencies import ServicesDependency
from app.modules.sourcing.reporting.narratives.schemas import (
    NarrativeResponse,
    NarrativeReviewRequest,
    NarrativeSubmissionRequest,
)
from app.modules.sourcing.reporting.narratives.store import (
    NarrativeNotFoundError,
    NarrativeNotReadyError,
    NarrativeReviewError,
)
from app.modules.sourcing.services import SourcingServices

_READ = require_permission(SourcingPermission.READ.value)
_REPORT = require_permission(SourcingPermission.REPORT.value)
_APPROVE = require_permission(SourcingPermission.APPROVE.value)


def _response(row: Any) -> NarrativeResponse:
    return NarrativeResponse(
        narrative_id=row["narrative_id"],
        report_run_id=row["report_run_id"],
        job_id=row["job_id"],
        llm_execution_id=row.get("llm_execution_id"),
        revision_number=row["revision_number"],
        model_id=row["model_id"],
        prompt_version=row["prompt_version"],
        schema_version=row["schema_version"],
        fact_sheet_hash=row["fact_sheet_hash"],
        anomaly_context_status=row["anomaly_context_status"],
        sections=row["sections"],
        cited_facts=list(row.get("cited_facts") or []),
        grounding_status=row["grounding_status"],
        grounding_errors=list(row.get("grounding_errors") or []),
        ai_generated=bool(row["ai_generated"]),
        review_status=row["review_status"],
        reviewed_by=row.get("reviewed_by"),
        reviewed_at=row.get("reviewed_at"),
        review_notes=row.get("review_notes"),
        created_at=row["created_at"],
    )


def _error(code: int, kind: str, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail={"code": kind, "message": message})


def _can_see_drafts(identity: AuthenticatedIdentity) -> bool:
    return bool(
        has_permission(identity, SourcingPermission.REPORT.value)
        or has_permission(identity, SourcingPermission.MANAGE.value)
        or has_permission(identity, SourcingPermission.APPROVE.value)
    )


def build_narrative_router(get_services: ServicesDependency) -> APIRouter:
    router = APIRouter()

    @router.post("/reports/{report_id}/narratives", summary="Generate a report narrative")
    def submit_narrative(
        report_id: uuid.UUID,
        payload: NarrativeSubmissionRequest,
        request: Request,
        response: Response,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_REPORT)],
    ) -> Any:
        try:
            _report, job, narrative_id, created = services.narrative_store.submit(
                report_id=report_id,
                submitted_by=identity.subject,
                idempotency_key=payload.idempotency_key,
                correlation_id=get_correlation_id(request),
            )
        except NarrativeNotReadyError as exc:
            if services.narrative_store.get_report(report_id) is None:
                raise _error(404, "report_not_found", "Report not found.") from exc
            raise _error(
                409, "report_not_completed", "Narratives require a completed report."
            ) from exc
        if narrative_id is not None:
            row = services.narrative_store.get(narrative_id)
            response.status_code = status.HTTP_200_OK
            return _response(row)
        response.headers["Location"] = f"/api/v1/sourcing/reports/{report_id}/narratives"
        response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return {
            "report_id": str(report_id),
            "job_id": str(job.id) if job is not None else None,
            "status": "QUEUED",
        }

    @router.get("/reports/{report_id}/narratives", summary="List report narratives")
    def list_narratives(
        report_id: uuid.UUID,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_READ)],
    ) -> Any:
        if services.narrative_store.get_report(report_id) is None:
            raise _error(404, "report_not_found", "Report not found.")
        rows = services.narrative_store.list_for_report(report_id)
        if not _can_see_drafts(identity):
            rows = [
                row
                for row in rows
                if row["review_status"] == "VALIDATED" and row["grounding_status"] == "PASSED"
            ]
        return {"items": [_response(row).model_dump(mode="json") for row in rows]}

    @router.post(
        "/reports/{report_id}/narratives/{narrative_id}/review",
        response_model=NarrativeResponse,
        summary="Validate or reject a narrative (sourcing.approve)",
    )
    def review_narrative(
        report_id: uuid.UUID,
        narrative_id: uuid.UUID,
        payload: NarrativeReviewRequest,
        request: Request,
        services: Annotated[SourcingServices, Depends(get_services)],
        identity: Annotated[AuthenticatedIdentity, Depends(_APPROVE)],
    ) -> NarrativeResponse:
        try:
            row = services.narrative_store.apply_review(
                report_id=report_id,
                narrative_id=narrative_id,
                action=payload.action,
                reviewed_by=identity.subject,
                correlation_id=get_correlation_id(request),
                notes=payload.notes,
            )
        except NarrativeNotFoundError as exc:
            raise _error(404, "narrative_not_found", "Narrative not found.") from exc
        except NarrativeReviewError as exc:
            raise _error(409, "narrative_review_invalid", str(exc)) from exc
        return _response(row)

    return router


__all__ = ["build_narrative_router"]
