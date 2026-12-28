"""Worker handler ``sourcing.report_narrative_generation`` (FR-RN-06).

Gateway call outside any DB transaction. Deterministic report completion
is never affected: LLM failure here fails only this narrative job.
"""

from __future__ import annotations

import uuid
from typing import Any, Final

from app.core.llm.errors import LlmError, LlmTransientError
from app.core.llm.gateway import LlmGateway
from app.core.llm.types import LlmRequest
from app.core.logging import get_logger
from app.core.persistence.job_store import JobClaim
from app.modules.sourcing.anomaly_runtime.read_store import AnomalyReadStore
from app.modules.sourcing.reporting.narratives.fact_sheet import build_fact_sheet
from app.modules.sourcing.reporting.narratives.prompts import (
    build_system_instruction,
    build_user_data,
)
from app.modules.sourcing.reporting.narratives.schemas import (
    PROMPT_VERSION,
    SCHEMA_VERSION,
    NarrativeOutput,
)
from app.modules.sourcing.reporting.narratives.store import JOB_TYPE, NarrativeStore
from app.modules.sourcing.reporting.narratives.verifier import verify_narrative
from app.workers.dispatcher import PermanentJobError, TransientJobError

logger = get_logger("app.modules.sourcing.reporting.narratives.handler")

_ERROR_PAYLOAD: Final[str] = "NARRATIVE_PAYLOAD_INVALID"
_ERROR_NOT_FOUND: Final[str] = "REPORT_RUN_NOT_FOUND"
_ERROR_DATABASE: Final[str] = "NARRATIVE_DATABASE_UNAVAILABLE"


class ReportNarrativeHandler:
    """Generate one grounded narrative for a completed report."""

    def __init__(
        self,
        *,
        gateway: LlmGateway,
        store: NarrativeStore,
        anomaly_store: AnomalyReadStore | None = None,
    ) -> None:
        self._gateway = gateway
        self._store = store
        self._anomaly_store = anomaly_store

    def __call__(self, claim: JobClaim) -> dict[str, Any]:
        if claim.job_type != JOB_TYPE:
            raise PermanentJobError(_ERROR_PAYLOAD)
        report_id = _payload_report_id(claim.payload)
        report = self._store.get_report(report_id)
        if report is None:
            raise PermanentJobError(_ERROR_NOT_FOUND)
        if report.generation_status.value != "COMPLETED":
            raise PermanentJobError(_ERROR_PAYLOAD)

        fact_sheet = build_fact_sheet(report, anomaly_store=self._anomaly_store)
        submitted_by = _payload_submitted_by(claim.payload) or report.submitted_by
        idempotency_key = _payload_idempotency_key(claim.payload) or str(claim.job_id)
        request = LlmRequest(
            task_name="report_narrative",
            system_instruction=build_system_instruction(),
            user_data=build_user_data(fact_sheet.payload()),
            prompt_version=PROMPT_VERSION,
            schema_version=SCHEMA_VERSION,
            module_id="sourcing",
            correlation_id=claim.correlation_id,
            job_id=claim.job_id,
            response_schema=NarrativeOutput.model_json_schema(),
        )
        try:
            response = self._gateway.invoke(request, NarrativeOutput)
        except LlmTransientError as exc:
            logger.warning(
                "narrative_generation_transient_failure",
                report_id=str(report_id),
                job_id=str(claim.job_id),
                error_code=exc.error_code,
            )
            raise TransientJobError(exc.error_code) from exc
        except LlmError as exc:
            logger.warning(
                "narrative_generation_permanent_failure",
                report_id=str(report_id),
                job_id=str(claim.job_id),
                error_code=exc.error_code,
            )
            raise PermanentJobError(exc.error_code) from exc

        verdict = verify_narrative(response.output, fact_sheet)
        grounding_errors = verdict["grounding_errors"]
        assert isinstance(grounding_errors, list)
        try:
            row, _created = self._store.record_narrative(
                report=report,
                job_id=claim.job_id,
                llm_execution_id=response.execution_id,
                correlation_id=claim.correlation_id,
                submitted_by=submitted_by,
                idempotency_key=idempotency_key,
                prompt_version=PROMPT_VERSION,
                schema_version=SCHEMA_VERSION,
                model_id=response.model_id,
                fact_sheet_hash=fact_sheet.fact_sheet_hash,
                anomaly_context_status=fact_sheet.anomaly_context_status,
                output=response.output,
                grounding_status=str(verdict["grounding_status"]),
                grounding_errors=list(grounding_errors),
            )
        except Exception as exc:
            logger.warning(
                "narrative_generation_store_failure",
                report_id=str(report_id),
                job_id=str(claim.job_id),
                error_class=type(exc).__name__,
            )
            raise TransientJobError(_ERROR_DATABASE) from exc
        logger.info(
            "narrative_generation_completed",
            report_id=str(report_id),
            job_id=str(claim.job_id),
            narrative_id=str(row["narrative_id"]),
            grounding_status=row["grounding_status"],
        )
        return {
            "report_id": str(report_id),
            "narrative_id": str(row["narrative_id"]),
            "grounding_status": row["grounding_status"],
            "review_status": row["review_status"],
        }


def _payload_report_id(payload: dict[str, Any]) -> uuid.UUID:
    raw = payload.get("report_id") if isinstance(payload, dict) else None
    try:
        return uuid.UUID(str(raw))
    except (TypeError, ValueError) as exc:
        raise PermanentJobError(_ERROR_PAYLOAD) from exc


def _payload_submitted_by(payload: dict[str, Any]) -> str | None:
    value = payload.get("submitted_by") if isinstance(payload, dict) else None
    return str(value) if value else None


def _payload_idempotency_key(payload: dict[str, Any]) -> str | None:
    value = payload.get("idempotency_key") if isinstance(payload, dict) else None
    return str(value) if value else None


__all__ = ["JOB_TYPE", "ReportNarrativeHandler"]
