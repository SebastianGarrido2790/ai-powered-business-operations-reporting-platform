"""Domain-neutral LLM contracts and settings (SDD 001 FR-LG-01/05/06).

No Sourcing types or provider-specific shapes live here (ADR-008, INV-002).
Raw prompt/body content is carried only in memory on the request; persisted
execution records are metadata-only (FR-LG-05).
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.llm.errors import LlmConfigurationError

T = TypeVar("T")

_STRICT = ConfigDict(extra="forbid", frozen=True)


class LlmUsage(BaseModel):
    """Token usage reported by a provider adapter (either count may be unknown)."""

    model_config = _STRICT

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class LlmPricing(BaseModel):
    """Configured per-million-token rates; ``None`` rates mean cost is unknown."""

    model_config = _STRICT

    input_per_million_usd: Decimal | None = Field(default=None, ge=0)
    output_per_million_usd: Decimal | None = Field(default=None, ge=0)
    pricing_version: str | None = None

    def estimate_cost_usd(self, usage: LlmUsage) -> Decimal | None:
        """Estimate USD cost, or ``None`` when any required input is unconfigured."""
        if self.input_per_million_usd is None or self.output_per_million_usd is None:
            return None
        if usage.input_tokens is None or usage.output_tokens is None:
            return None
        cost = (
            Decimal(usage.input_tokens) * self.input_per_million_usd
            + Decimal(usage.output_tokens) * self.output_per_million_usd
        ) / Decimal(1_000_000)
        return cost.quantize(Decimal("0.000001"))


class LlmSettings(BaseSettings):
    """LLM gateway settings from ``LLM_*`` environment variables (FR-LG-06)."""

    model_config = SettingsConfigDict(
        env_prefix="LLM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    provider: str | None = None
    model_id: str | None = None
    api_key: SecretStr | None = None
    base_url: str | None = None
    timeout_seconds: float = Field(default=30.0, gt=0)
    max_input_chars: int = Field(default=200_000, gt=0)
    max_output_tokens: int = Field(default=4096, gt=0)
    job_wall_clock_budget_seconds: int = Field(default=240, ge=1, le=290)
    input_price_per_million_usd: Decimal | None = Field(default=None, ge=0)
    output_price_per_million_usd: Decimal | None = Field(default=None, ge=0)
    pricing_version: str | None = None

    def require_live_configuration(self) -> tuple[str, str]:
        """Return ``(provider, model_id)``, failing closed when unconfigured."""
        if not self.provider or not self.model_id:
            raise LlmConfigurationError(
                "LLM provider/model are not configured", error_code="configuration_error"
            )
        if self.api_key is None or not self.api_key.get_secret_value():
            raise LlmConfigurationError(
                "LLM API key is not configured", error_code="configuration_error"
            )
        return self.provider, self.model_id

    def pricing(self) -> LlmPricing:
        """Build the pricing view from settings (never hard-coded rates)."""
        return LlmPricing(
            input_per_million_usd=self.input_price_per_million_usd,
            output_per_million_usd=self.output_price_per_million_usd,
            pricing_version=self.pricing_version,
        )


class LlmRequest(BaseModel):
    """One bounded LLM invocation request (FR-LG-01)."""

    model_config = _STRICT

    task_name: str
    system_instruction: str
    user_data: str
    prompt_version: str
    schema_version: str
    module_id: str
    correlation_id: str | None = None
    job_id: UUID | None = None
    response_schema: dict[str, object] | None = None
    max_input_chars: int | None = Field(default=None, gt=0)
    max_output_tokens: int | None = Field(default=None, gt=0)
    timeout_seconds: float | None = Field(default=None, gt=0)


class LlmAdapterResponse(BaseModel):
    """Normalized provider output: raw JSON text plus usage (no vendor types)."""

    model_config = _STRICT

    content: str
    provider: str
    model_id: str
    usage: LlmUsage = Field(default_factory=LlmUsage)


class LlmResponse(BaseModel, Generic[T]):
    """Validated structured output plus execution metadata."""

    model_config = ConfigDict(extra="forbid", frozen=True, arbitrary_types_allowed=True)

    output: T
    usage: LlmUsage
    provider: str
    model_id: str
    execution_id: UUID | None = None
    estimated_cost_usd: Decimal | None = None
    latency_ms: int = Field(ge=0)


class LlmExecutionRecord(BaseModel):
    """Metadata-only execution row persisted for every attempt (FR-LG-05)."""

    model_config = _STRICT

    provider: str
    model_id: str
    task_name: str
    module_id: str
    prompt_version: str
    schema_version: str
    outcome: Literal["SUCCEEDED", "FAILED"]
    latency_ms: int = Field(ge=0)
    job_id: UUID | None = None
    correlation_id: str | None = None
    pricing_version: str | None = None
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    estimated_cost_usd: Decimal | None = Field(default=None, ge=0)
    error_code: str | None = None
    execution_id: UUID | None = None
    created_at: datetime | None = None


__all__ = [
    "LlmAdapterResponse",
    "LlmExecutionRecord",
    "LlmPricing",
    "LlmRequest",
    "LlmResponse",
    "LlmSettings",
    "LlmUsage",
]
