"""Closed narrative contracts (SDD 004 FR-RN-04/07)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

PROMPT_VERSION = "narr-v1"
SCHEMA_VERSION = "1.0.0"
_STRICT = ConfigDict(extra="forbid", frozen=True)


class NarrativeClaim(BaseModel):
    """One claim slot: prose plus the fact keys it is grounded in."""

    model_config = _STRICT

    text: str = Field(min_length=1)
    fact_refs: list[str] = Field(default_factory=list)


class NarrativeSection(BaseModel):
    model_config = _STRICT

    section: Literal["summary", "kpi_highlights", "risk_and_anomalies", "limitations"]
    claims: list[NarrativeClaim] = Field(default_factory=list)


class NarrativeOutput(BaseModel):
    """Strict structured output requested from the LLM (FR-RN-04)."""

    model_config = _STRICT

    sections: list[NarrativeSection] = Field(min_length=1)


class NarrativeSubmissionRequest(BaseModel):
    model_config = _STRICT

    idempotency_key: str = Field(min_length=1, max_length=255)


class NarrativeReviewRequest(BaseModel):
    model_config = _STRICT

    action: Literal["VALIDATED", "REJECTED"]
    notes: str | None = None


class NarrativeResponse(BaseModel):
    model_config = _STRICT

    narrative_id: UUID
    report_run_id: UUID
    job_id: UUID
    llm_execution_id: UUID | None = None
    revision_number: int
    model_id: str
    prompt_version: str
    schema_version: str
    fact_sheet_hash: str
    anomaly_context_status: str
    sections: list[NarrativeSection]
    cited_facts: list[str]
    grounding_status: str
    grounding_errors: list[dict[str, object]]
    ai_generated: bool
    review_status: str
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    created_at: datetime


__all__ = [
    "PROMPT_VERSION",
    "SCHEMA_VERSION",
    "NarrativeClaim",
    "NarrativeOutput",
    "NarrativeResponse",
    "NarrativeReviewRequest",
    "NarrativeSection",
    "NarrativeSubmissionRequest",
]
