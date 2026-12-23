"""Deterministic fake LLM client for tests (SDD 001 Part A).

Scripted responses/failures only; never performs network calls.
"""

from __future__ import annotations

import json
from collections import deque
from collections.abc import Mapping
from typing import Any

from app.core.llm.errors import LlmError, LlmPermanentError
from app.core.llm.types import LlmAdapterResponse, LlmRequest, LlmUsage


class FakeLlmClient:
    """Scripted ``LlmClient`` capturing every request for assertions."""

    def __init__(
        self,
        outcomes: Any = None,
        *,
        provider: str = "fake",
        model_id: str = "fake-model",
    ) -> None:
        self._outcomes: deque[LlmAdapterResponse | LlmError] = deque(outcomes or [])
        self.provider = provider
        self.model_id = model_id
        self.calls: list[LlmRequest] = []

    def queue(self, outcome: LlmAdapterResponse | LlmError) -> None:
        """Append one scripted outcome (response or error) to the queue."""
        self._outcomes.append(outcome)

    def respond_payload(
        self,
        payload: Mapping[str, Any],
        *,
        usage: LlmUsage | None = None,
        provider: str | None = None,
        model_id: str | None = None,
    ) -> LlmAdapterResponse:
        """Queue a JSON-object response built from ``payload`` and return it."""
        response = LlmAdapterResponse(
            content=json.dumps(payload, sort_keys=True),
            provider=provider or self.provider,
            model_id=model_id or self.model_id,
            usage=usage or LlmUsage(input_tokens=10, output_tokens=5),
        )
        self.queue(response)
        return response

    def respond_raw(
        self,
        content: str,
        *,
        usage: LlmUsage | None = None,
        provider: str | None = None,
        model_id: str | None = None,
    ) -> LlmAdapterResponse:
        """Queue a raw-text response (for malformed-JSON tests) and return it."""
        response = LlmAdapterResponse(
            content=content,
            provider=provider or self.provider,
            model_id=model_id or self.model_id,
            usage=usage or LlmUsage(input_tokens=10, output_tokens=5),
        )
        self.queue(response)
        return response

    def fail(self, error: LlmError) -> LlmError:
        """Queue a scripted error and return it."""
        self.queue(error)
        return error

    def complete(self, request: LlmRequest) -> LlmAdapterResponse:
        """Pop the next scripted outcome; record the call either way."""
        self.calls.append(request)
        if not self._outcomes:
            raise LlmPermanentError(
                "fake LLM client has no scripted response", error_code="fake_exhausted"
            )
        outcome = self._outcomes.popleft()
        if isinstance(outcome, LlmError):
            raise outcome
        return outcome


__all__ = ["FakeLlmClient"]
