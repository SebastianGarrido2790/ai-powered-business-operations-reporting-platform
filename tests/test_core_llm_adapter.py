"""Gemini adapter tests with mocked httpx transport (SDD 001 Part B)."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from app.core.llm.adapters.gemini import GeminiLlmClient, sanitize_gemini_schema
from app.core.llm.errors import (
    LlmConfigurationError,
    LlmPermanentError,
    LlmSafetyRefusalError,
    LlmTransientError,
)
from app.core.llm.gateway import LlmGateway
from app.core.llm.types import LlmRequest, LlmSettings


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    intent: str


def _settings(**overrides: object) -> LlmSettings:
    values: dict[str, object] = {
        "provider": "gemini",
        "model_id": "gemini-test-model",
        "api_key": "test-key-value",
    }
    values.update(overrides)
    return LlmSettings(**values)  # type: ignore[arg-type]


def _request() -> LlmRequest:
    return LlmRequest(
        task_name="classify",
        system_instruction="Classify.",
        user_data="untrusted body",
        prompt_version="probe-v1",
        schema_version="probe-1.0.0",
        module_id="sourcing",
        response_schema=_Out.model_json_schema(),
    )


def _client(handler: object) -> GeminiLlmClient:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    return GeminiLlmClient(_settings(), transport=transport)


def test_successful_structured_response_normalizes() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"parts": [{"text": json.dumps({"intent": "delivery_delay"})}]},
                    }
                ],
                "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 7},
            },
        )

    client = _client(handler)
    try:
        gateway = LlmGateway(client, _settings())
        response = gateway.invoke(_request(), _Out)
    finally:
        client.close()
    assert response.output.intent == "delivery_delay"
    assert response.provider == "gemini"
    assert response.usage.input_tokens == 42
    assert response.usage.output_tokens == 7
    sent = json.loads(requests[0].content)
    config = sent["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["thinkingConfig"] == {"thinkingBudget": 0}
    assert config["responseSchema"]["type"] == "OBJECT"
    assert requests[0].headers["x-goog-api-key"] == "test-key-value"


@pytest.mark.parametrize(
    "status,exc_type,retryable",
    [
        (429, LlmTransientError, True),
        (503, LlmTransientError, True),
        (401, LlmPermanentError, False),
        (403, LlmPermanentError, False),
        (404, LlmPermanentError, False),
    ],
)
def test_http_error_classification(status: int, exc_type: type[Exception], retryable: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": "secret-details"}})

    client = _client(handler)
    try:
        with pytest.raises(exc_type) as excinfo:
            client.complete(_request())
    finally:
        client.close()
    assert excinfo.value.retryable is retryable  # type: ignore[attr-defined]
    assert "secret-details" not in str(excinfo.value)


def test_timeout_maps_to_transient() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    client = _client(handler)
    try:
        with pytest.raises(LlmTransientError) as excinfo:
            client.complete(_request())
    finally:
        client.close()
    assert excinfo.value.error_code == "timeout"


def test_safety_finish_reason_maps_to_refusal() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "candidates": [{"finishReason": "SAFETY", "content": {"parts": [{"text": "{}"}]}}]
            },
        )

    client = _client(handler)
    try:
        with pytest.raises(LlmSafetyRefusalError):
            client.complete(_request())
    finally:
        client.close()


def test_missing_key_fails_closed_without_http_call() -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json={})

    client = GeminiLlmClient(
        _settings(api_key=None),
        transport=httpx.MockTransport(handler),
    )
    try:
        with pytest.raises(LlmConfigurationError):
            client.complete(_request())
    finally:
        client.close()
    assert called is False


def test_schema_sanitizer_uppercases_types_and_drops_annotations() -> None:
    cleaned = sanitize_gemini_schema(
        {
            "$schema": "http://json-schema.org/draft-07/schema#",
            "additionalProperties": False,
            "title": "ProbeOutput",
            "type": "object",
            "properties": {"intent": {"type": "string", "title": "Intent"}},
            "required": ["intent"],
        }
    )
    assert cleaned == {
        "type": "OBJECT",
        "properties": {"intent": {"type": "STRING"}},
        "required": ["intent"],
    }
