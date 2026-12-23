"""Normalized LLM error taxonomy (SDD 001 FR-LG-02/03/04, D-01.2).

Error messages are sanitized by construction: adapters classify provider
failures here and must never embed response bodies, headers, or secrets.
"""

from __future__ import annotations


class LlmError(Exception):
    """Base class for normalized LLM failures."""

    retryable = False
    error_code = "llm_error"

    def __init__(self, message: str, *, error_code: str | None = None) -> None:
        super().__init__(message)
        if error_code is not None:
            self.error_code = error_code


class LlmPermanentError(LlmError):
    """Failure that retrying the identical call cannot fix."""

    retryable = False


class LlmTransientError(LlmError):
    """Failure expected to succeed on a later bounded worker retry."""

    retryable = True
    error_code = "provider_unavailable"


class LlmValidationError(LlmPermanentError):
    """Malformed JSON or schema-validation failure (zero repair retries)."""

    error_code = "schema_validation_failed"


class LlmInputLimitError(LlmPermanentError):
    """Input exceeded the configured character cap (fail closed, no truncation)."""

    error_code = "input_limit_exceeded"


class LlmConfigurationError(LlmPermanentError):
    """Missing or invalid LLM configuration/credentials (fail closed)."""

    error_code = "configuration_error"


class LlmSafetyRefusalError(LlmPermanentError):
    """Provider refused the request on safety/content grounds."""

    error_code = "safety_refusal"


def error_for_http_status(status_code: int) -> LlmError:
    """Classify an HTTP status into the permanent/transient taxonomy (FR-LG-04)."""
    if status_code == 429:
        return LlmTransientError("provider rate limited the request", error_code="rate_limited")
    if status_code in (401, 403):
        return LlmPermanentError(
            "provider rejected credentials", error_code="authentication_failed"
        )
    if status_code == 404:
        return LlmPermanentError("provider model not found", error_code="model_not_found")
    if 500 <= status_code <= 599:
        return LlmTransientError(
            "provider returned a server error", error_code="provider_unavailable"
        )
    if status_code >= 400:
        return LlmPermanentError("provider rejected the request", error_code="provider_rejected")
    return LlmPermanentError("unexpected provider status", error_code="provider_rejected")


def timeout_error() -> LlmTransientError:
    """Transient timeout classification used by adapters."""
    return LlmTransientError("provider call timed out", error_code="timeout")


__all__ = [
    "LlmConfigurationError",
    "LlmError",
    "LlmInputLimitError",
    "LlmPermanentError",
    "LlmSafetyRefusalError",
    "LlmTransientError",
    "LlmValidationError",
    "error_for_http_status",
    "timeout_error",
]
