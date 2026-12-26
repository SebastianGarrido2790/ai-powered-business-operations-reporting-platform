"""Google Gemini adapter over direct ``httpx`` REST (D-02.1 Option A).

Uses the classic ``v1beta`` ``generateContent`` structured-output surface
(``responseMimeType: application/json`` + ``responseSchema``). Zero SDK
retries are configured anywhere: transport errors are classified once
into the normalized taxonomy and the durable worker owns retry scheduling.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx

from app.core.llm.errors import (
    LlmConfigurationError,
    LlmSafetyRefusalError,
    LlmTransientError,
    error_for_http_status,
    timeout_error,
)
from app.core.llm.types import (
    LlmAdapterResponse,
    LlmRequest,
    LlmSettings,
    LlmUsage,
)

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
PROVIDER_NAME = "gemini"


def sanitize_gemini_schema(schema: Mapping[str, Any]) -> dict[str, Any]:
    """Convert a JSON Schema to the classic Gemini ``responseSchema`` dialect.

    Type names are upper-cased (``string`` -> ``STRING``) and JSON-Schema
    annotation keys the classic API rejects are dropped. ``$ref``/``$defs``
    are not expanded; keep probe/domain schemas flat (documented limitation).
    """
    cleaned: dict[str, Any] = {}
    for key, value in schema.items():
        # Classic Gemini responseSchema rejects non-OpenAPI-subset keys
        # (400 INVALID_ARGUMENT on additionalProperties/title).
        if key in {"$schema", "$defs", "$id", "$comment", "additionalProperties", "title"}:
            continue
        if key == "type" and isinstance(value, str):
            cleaned[key] = value.upper()
        elif key == "type" and isinstance(value, list):
            cleaned[key] = [str(item).upper() for item in value]
        elif isinstance(value, Mapping):
            cleaned[key] = sanitize_gemini_schema(value)
        elif isinstance(value, list):
            cleaned[key] = [
                sanitize_gemini_schema(item) if isinstance(item, Mapping) else item
                for item in value
            ]
        else:
            cleaned[key] = value
    return cleaned


class GeminiLlmClient:
    """Single-provider Gemini adapter satisfying the ``LlmClient`` protocol."""

    def __init__(
        self,
        settings: LlmSettings,
        *,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        timeout = httpx.Timeout(settings.timeout_seconds)
        self._client = client or httpx.Client(timeout=timeout, transport=transport)
        self._owns_client = client is None

    def close(self) -> None:
        """Close the underlying HTTP client when this adapter created it."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> GeminiLlmClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def list_models(self) -> list[str]:
        """List model names available to the configured key (probe support)."""
        self._require_key()
        try:
            response = self._client.get(
                f"{self._base_url()}/models",
                headers=self._headers(),
            )
        except httpx.TimeoutException as exc:
            raise timeout_error() from exc
        except httpx.HTTPError as exc:
            raise LlmTransientError(
                "network error contacting provider", error_code="network_error"
            ) from exc
        if response.status_code >= 400:
            raise error_for_http_status(response.status_code)
        payload = response.json()
        names: list[str] = []
        for model in payload.get("models", []):
            if "generateContent" in model.get("supportedGenerationMethods", []):
                names.append(str(model.get("name", "")).removeprefix("models/"))
        return sorted(names)

    def complete(self, request: LlmRequest) -> LlmAdapterResponse:
        """Run one Gemini ``generateContent`` call and normalize the result."""
        _, model_id = self._require_configuration()
        generation_config: dict[str, Any] = {
            "temperature": 0,
            # Structured extraction/classification is deterministic work;
            # thinking tokens drive latency/cost with no grounding benefit
            # (D-02 probe finding, 2026-12-25: uncontrolled thinking timed
            # out on the free tier). Dialect supported by gemini-3.8-flash.
            "thinkingConfig": {"thinkingBudget": 0},
            "maxOutputTokens": request.max_output_tokens or self._settings.max_output_tokens,
            "responseMimeType": "application/json",
        }
        if request.response_schema is not None:
            generation_config["responseSchema"] = sanitize_gemini_schema(request.response_schema)
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": request.system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": request.user_data}]}],
            "generationConfig": generation_config,
        }
        try:
            response = self._client.post(
                f"{self._base_url()}/models/{model_id}:generateContent",
                headers=self._headers(),
                json=payload,
            )
        except httpx.TimeoutException as exc:
            raise timeout_error() from exc
        except httpx.HTTPError as exc:
            raise LlmTransientError(
                "network error contacting provider", error_code="network_error"
            ) from exc
        if response.status_code >= 400:
            raise error_for_http_status(response.status_code)
        return self._normalize(response.json(), model_id)

    def _base_url(self) -> str:
        return (self._settings.base_url or DEFAULT_BASE_URL).rstrip("/")

    def _headers(self) -> dict[str, str]:
        api_key = self._settings.api_key
        return {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key.get_secret_value() if api_key else "",
        }

    def _require_key(self) -> None:
        """Fail closed unless an API key is configured (model not required)."""
        if self._settings.provider not in (None, PROVIDER_NAME):
            raise LlmConfigurationError(
                f"Gemini adapter requires provider={PROVIDER_NAME!r}",
                error_code="configuration_error",
            )
        api_key = self._settings.api_key
        if api_key is None or not api_key.get_secret_value():
            raise LlmConfigurationError(
                "LLM API key is not configured", error_code="configuration_error"
            )

    def _require_configuration(self) -> tuple[str, str]:
        provider, model_id = self._settings.require_live_configuration()
        if provider != PROVIDER_NAME:
            raise LlmConfigurationError(
                f"Gemini adapter requires provider={PROVIDER_NAME!r}",
                error_code="configuration_error",
            )
        return provider, model_id

    def _normalize(self, payload: Mapping[str, Any], model_id: str) -> LlmAdapterResponse:
        feedback = payload.get("promptFeedback") or {}
        if isinstance(feedback, Mapping) and feedback.get("blockReason"):
            raise LlmSafetyRefusalError("provider blocked the prompt on safety grounds")
        candidates = payload.get("candidates") or []
        if not candidates or not isinstance(candidates[0], Mapping):
            raise LlmTransientError(
                "provider returned no candidates", error_code="provider_response_invalid"
            )
        candidate = candidates[0]
        finish_reason = str(candidate.get("finishReason", ""))
        if finish_reason in {"SAFETY", "PROHIBITED_CONTENT"}:
            raise LlmSafetyRefusalError("provider refused the completion on safety grounds")
        content = candidate.get("content") or {}
        parts = content.get("parts") or [] if isinstance(content, Mapping) else []
        text = "".join(str(part.get("text", "")) for part in parts if isinstance(part, Mapping))
        if not text:
            raise LlmTransientError(
                "provider returned empty content", error_code="provider_response_invalid"
            )
        usage_meta = payload.get("usageMetadata") or {}
        usage = LlmUsage(
            input_tokens=_as_int(usage_meta.get("promptTokenCount"))
            if isinstance(usage_meta, Mapping)
            else None,
            output_tokens=_as_int(usage_meta.get("candidatesTokenCount"))
            if isinstance(usage_meta, Mapping)
            else None,
        )
        return LlmAdapterResponse(
            content=text,
            provider=PROVIDER_NAME,
            model_id=model_id,
            usage=usage,
        )


def _as_int(value: object) -> int | None:
    return value if isinstance(value, int) and value >= 0 else None


__all__ = ["DEFAULT_BASE_URL", "GeminiLlmClient", "sanitize_gemini_schema"]
