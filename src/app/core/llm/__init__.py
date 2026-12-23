"""Provider-neutral LLM gateway (Platform Core, ADR-008).

Public exports only; provider adapters (Stage 3) are never auto-imported.
"""

from app.core.llm.errors import (
    LlmConfigurationError,
    LlmError,
    LlmInputLimitError,
    LlmPermanentError,
    LlmSafetyRefusalError,
    LlmTransientError,
    LlmValidationError,
    error_for_http_status,
    timeout_error,
)
from app.core.llm.fake import FakeLlmClient
from app.core.llm.gateway import LlmClient, LlmGateway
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

__all__ = [
    "FakeLlmClient",
    "LlmAdapterResponse",
    "LlmClient",
    "LlmConfigurationError",
    "LlmError",
    "LlmExecutionRecord",
    "LlmExecutionStore",
    "LlmGateway",
    "LlmInputLimitError",
    "LlmPermanentError",
    "LlmPricing",
    "LlmRequest",
    "LlmResponse",
    "LlmSafetyRefusalError",
    "LlmSettings",
    "LlmTransientError",
    "LlmUsage",
    "LlmValidationError",
    "error_for_http_status",
    "timeout_error",
]
