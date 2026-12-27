"""Worker handler ``sourcing.message_processing`` (SDD 003 FR-CI-07).

The LLM call executes outside any DB transaction; a short transaction
persists the assessment afterwards. Job completes ``SUCCEEDED`` once the
assessment exists — business review state lives on the assessment row,
never on ``JobStatus.NEEDS_REVIEW``. Raw bodies are never logged.
"""

from __future__ import annotations

import uuid
from typing import Any, Final

from app.core.llm.errors import LlmError, LlmTransientError
from app.core.llm.gateway import LlmGateway
from app.core.llm.types import LlmRequest
from app.core.logging import get_logger
from app.core.persistence.job_store import JobClaim
from app.modules.sourcing.communications.prompts import (
    build_system_instruction,
    build_user_data,
)
from app.modules.sourcing.communications.resolution import (
    resolve_entities,
    validation_checks,
)
from app.modules.sourcing.communications.routing import RoutingPolicy
from app.modules.sourcing.communications.schemas import (
    PROMPT_VERSION,
    SCHEMA_VERSION,
    CommunicationExtractionOutput,
)
from app.modules.sourcing.communications.store import JOB_TYPE, CommunicationStore
from app.workers.dispatcher import PermanentJobError, TransientJobError

logger = get_logger("app.modules.sourcing.communications.handler")

_ERROR_PAYLOAD: Final[str] = "MESSAGE_PAYLOAD_INVALID"
_ERROR_NOT_FOUND: Final[str] = "SUPPLIER_MESSAGE_NOT_FOUND"
_ERROR_DATABASE: Final[str] = "MESSAGE_DATABASE_UNAVAILABLE"


class MessageProcessingHandler:
    """Classify/extract one supplier message via the Core LLM gateway."""

    def __init__(
        self,
        *,
        gateway: LlmGateway,
        store: CommunicationStore,
        lookup: object,
        routing: RoutingPolicy,
    ) -> None:
        self._gateway = gateway
        self._store = store
        self._lookup = lookup
        self._routing = routing

    def __call__(self, claim: JobClaim) -> dict[str, Any]:
        if claim.job_type != JOB_TYPE:
            raise PermanentJobError(_ERROR_PAYLOAD)
        message_id = _payload_message_id(claim.payload)
        message = self._store.get_message(message_id)
        if message is None:
            raise PermanentJobError(_ERROR_NOT_FOUND)

        request = LlmRequest(
            task_name="message_classification",
            system_instruction=build_system_instruction(),
            user_data=build_user_data(message.get("subject"), str(message["body"])),
            prompt_version=PROMPT_VERSION,
            schema_version=SCHEMA_VERSION,
            module_id="sourcing",
            correlation_id=claim.correlation_id,
            job_id=claim.job_id,
            response_schema=CommunicationExtractionOutput.model_json_schema(),
        )
        try:
            response = self._gateway.invoke(request, CommunicationExtractionOutput)
        except LlmTransientError as exc:
            logger.warning(
                "message_processing_transient_failure",
                message_id=str(message_id),
                job_id=str(claim.job_id),
                error_code=exc.error_code,
            )
            raise TransientJobError(exc.error_code) from exc
        except LlmError as exc:
            logger.warning(
                "message_processing_permanent_failure",
                message_id=str(message_id),
                job_id=str(claim.job_id),
                error_code=exc.error_code,
            )
            raise PermanentJobError(exc.error_code) from exc

        output = response.output
        resolution = resolve_entities(
            output,
            lookup=self._lookup,  # type: ignore[arg-type]
            po_requiring_intents=self._routing.po_requiring_intents,
        )
        checks = validation_checks(output, body=str(message["body"]), entity_resolution=resolution)
        requires_review, reasons = self._routing.route(
            intent=output.intent.value,
            entity_resolution=resolution,
            validation_checks=checks,
            advisory_confidence=output.advisory_confidence,
        )
        try:
            assessment, _created = self._store.record_assessment(
                message_id=message_id,
                job_id=claim.job_id,
                llm_execution_id=response.execution_id,
                correlation_id=claim.correlation_id,
                prompt_version=PROMPT_VERSION,
                schema_version=SCHEMA_VERSION,
                model_id=response.model_id,
                output=output,
                entity_resolution=resolution,
                validation=checks,
                requires_review=requires_review,
                review_reasons=reasons,
            )
        except Exception as exc:
            logger.warning(
                "message_processing_store_failure",
                message_id=str(message_id),
                job_id=str(claim.job_id),
                error_class=type(exc).__name__,
            )
            raise TransientJobError(_ERROR_DATABASE) from exc
        logger.info(
            "message_processing_completed",
            message_id=str(message_id),
            job_id=str(claim.job_id),
            assessment_id=str(assessment["assessment_id"]),
            requires_review=requires_review,
        )
        return {
            "message_id": str(message_id),
            "assessment_id": str(assessment["assessment_id"]),
            "review_status": assessment["review_status"],
        }


def _payload_message_id(payload: dict[str, Any]) -> uuid.UUID:
    raw = payload.get("message_id") if isinstance(payload, dict) else None
    try:
        return uuid.UUID(str(raw))
    except (TypeError, ValueError) as exc:
        raise PermanentJobError(_ERROR_PAYLOAD) from exc


__all__ = ["JOB_TYPE", "MessageProcessingHandler"]
