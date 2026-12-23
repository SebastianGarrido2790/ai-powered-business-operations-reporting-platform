"""Provider-neutral LLM gateway (SDD 001 FR-LG-01..05, D-01/D-01.2).

The gateway performs exactly one adapter call per invocation (0 retries;
the durable worker owns retry scheduling), enforces the input cap fail-
closed, validates structured output strictly, estimates cost from config,
and appends one metadata-only execution row per attempt.
"""

from __future__ import annotations

import json
import time
from decimal import Decimal
from typing import Literal, Protocol, TypeVar, runtime_checkable
from uuid import UUID

import structlog
from pydantic import BaseModel, ValidationError

from app.core.llm.errors import LlmError, LlmInputLimitError, LlmValidationError
from app.core.llm.store import LlmExecutionStore
from app.core.llm.types import (
    LlmAdapterResponse,
    LlmExecutionRecord,
    LlmPricing,
    LlmRequest,
    LlmResponse,
    LlmSettings,
    LlmUsage,
)

T = TypeVar("T", bound=BaseModel)
logger = structlog.get_logger("app.core.llm.gateway")


@runtime_checkable
class LlmClient(Protocol):
    """Adapter protocol: one normalized call, no vendor types leak across."""

    def complete(self, request: LlmRequest) -> LlmAdapterResponse:
        """Execute one provider call honoring request limits/timeout."""
        ...


class LlmGateway:
    """Validating, recording wrapper around a single ``LlmClient`` adapter."""

    def __init__(
        self,
        client: LlmClient,
        settings: LlmSettings | None = None,
        *,
        store: LlmExecutionStore | None = None,
        pricing: LlmPricing | None = None,
    ) -> None:
        self._client = client
        self._settings = settings or LlmSettings()
        self._store = store
        self._pricing = pricing or self._settings.pricing()

    def invoke(self, request: LlmRequest, schema: type[T]) -> LlmResponse[T]:
        """Run one bounded call, validate strictly, record metadata, return typed output."""
        started = time.monotonic()
        provider = self._settings.provider or "unknown"
        model_id = self._settings.model_id or "unknown"
        max_input = request.max_input_chars or self._settings.max_input_chars
        input_length = len(request.system_instruction) + len(request.user_data)
        if input_length > max_input:
            error: LlmError = LlmInputLimitError(
                f"input length {input_length} exceeds limit {max_input}"
            )
            self._record(request, provider, model_id, "FAILED", started, None, None, error)
            raise error
        try:
            adapter_response = self._client.complete(request)
        except LlmError as exc:
            self._record(request, provider, model_id, "FAILED", started, None, None, exc)
            raise
        provider = adapter_response.provider
        model_id = adapter_response.model_id
        usage = adapter_response.usage
        try:
            parsed: object = json.loads(adapter_response.content)
        except json.JSONDecodeError:
            error = LlmValidationError(
                "provider returned malformed JSON", error_code="malformed_json"
            )
            self._record(request, provider, model_id, "FAILED", started, usage, None, error)
            raise error from None
        try:
            output = schema.model_validate(parsed)
        except ValidationError as exc:
            locations = [".".join(str(part) for part in item["loc"]) for item in exc.errors()]
            error = LlmValidationError(
                "provider output failed schema validation: " + ", ".join(locations)
            )
            self._record(request, provider, model_id, "FAILED", started, usage, None, error)
            raise error from None
        cost = self._pricing.estimate_cost_usd(usage)
        execution_id = self._record(
            request, provider, model_id, "SUCCEEDED", started, usage, cost, None
        )
        latency_ms = int(round((time.monotonic() - started) * 1000))
        return LlmResponse[T](
            output=output,
            usage=usage,
            provider=provider,
            model_id=model_id,
            execution_id=execution_id,
            estimated_cost_usd=cost,
            latency_ms=latency_ms,
        )

    def _record(
        self,
        request: LlmRequest,
        provider: str,
        model_id: str,
        outcome: Literal["SUCCEEDED", "FAILED"],
        started: float,
        usage: LlmUsage | None,
        cost: Decimal | None,
        error: LlmError | None,
    ) -> UUID | None:
        record = LlmExecutionRecord(
            provider=provider,
            model_id=model_id,
            task_name=request.task_name,
            module_id=request.module_id,
            prompt_version=request.prompt_version,
            schema_version=request.schema_version,
            outcome=outcome,
            latency_ms=max(0, int(round((time.monotonic() - started) * 1000))),
            job_id=request.job_id,
            correlation_id=request.correlation_id,
            pricing_version=self._pricing.pricing_version,
            input_tokens=usage.input_tokens if usage else None,
            output_tokens=usage.output_tokens if usage else None,
            estimated_cost_usd=cost,
            error_code=error.error_code if error is not None else None,
        )
        execution_id: UUID | None = None
        if self._store is not None:
            try:
                execution_id = self._store.record(record)
            except Exception:  # never mask the invocation outcome with telemetry failure
                logger.warning(
                    "llm_execution_record_failed",
                    task_name=request.task_name,
                    module_id=request.module_id,
                    outcome=outcome,
                )
        logger.info(
            "llm_execution",
            task_name=request.task_name,
            module_id=request.module_id,
            provider=provider,
            model_id=model_id,
            outcome=outcome,
            error_code=record.error_code,
            latency_ms=record.latency_ms,
            correlation_id=request.correlation_id,
        )
        return execution_id


__all__ = ["LlmClient", "LlmGateway"]
