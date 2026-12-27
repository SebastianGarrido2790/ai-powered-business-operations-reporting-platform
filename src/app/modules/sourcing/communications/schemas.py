"""Closed taxonomy and extraction contracts (SDD 003 FR-CI-02/03).

Governed by D-06: versioned ``extra="forbid"`` models, nullable fields
instead of fabrication, verbatim evidence spans.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.sourcing.communications.taxonomy import Intent, SuggestedUrgency

SCHEMA_VERSION = "1.0.0"
PROMPT_VERSION = "comm-v1"
_STRICT = ConfigDict(extra="forbid", frozen=True)


class DateRole(StrEnum):
    NEW_COMMITTED_DATE = "new_committed_date"
    SHIPPED_DATE = "shipped_date"
    DELIVERED_DATE = "delivered_date"
    QUOTE_VALID_UNTIL = "quote_valid_until"
    OTHER = "other"


class MentionedDate(BaseModel):
    model_config = _STRICT

    value: date
    role: DateRole


class MentionedQuantity(BaseModel):
    model_config = _STRICT

    value: Decimal = Field(gt=0)
    unit: str = Field(min_length=1)


class MentionedPrice(BaseModel):
    model_config = _STRICT

    value: Decimal = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    basis: Literal["unit", "total", "unspecified"]


class CommunicationExtractionOutput(BaseModel):
    """Strict structured output requested from the LLM (FR-CI-02)."""

    model_config = _STRICT

    intent: Intent
    suggested_urgency: SuggestedUrgency = SuggestedUrgency.UNKNOWN
    referenced_po_numbers: list[str] = Field(default_factory=list)
    referenced_quote_numbers: list[str] = Field(default_factory=list)
    referenced_requisition_numbers: list[str] = Field(default_factory=list)
    referenced_delivery_numbers: list[str] = Field(default_factory=list)
    mentioned_supplier_name: str | None = None
    mentioned_dates: list[MentionedDate] = Field(default_factory=list)
    mentioned_quantities: list[MentionedQuantity] = Field(default_factory=list)
    mentioned_prices: list[MentionedPrice] = Field(default_factory=list)
    evidence_spans: list[str] = Field(default_factory=list)
    advisory_confidence: Decimal | None = Field(default=None, ge=0, le=1)


class MessageSubmissionRequest(BaseModel):
    """API submission envelope for one supplier communication (FR-CI-01)."""

    model_config = _STRICT

    source_id: str
    external_message_id: str
    sender_identifier: str | None = None
    subject: str | None = None
    body: str = Field(min_length=1)
    received_at: datetime | None = None
    data_origin: str = "synthetic"

    @field_validator("source_id", "external_message_id", mode="before")
    @classmethod
    def _non_blank(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            raise ValueError("must not be blank")
        return value


class MessageResponse(BaseModel):
    model_config = _STRICT

    message_id: UUID
    job_id: UUID | None = None
    source_id: str
    external_message_id: str
    sender_identifier: str | None = None
    subject: str | None = None
    body: str
    data_origin: str
    submitted_by: str
    received_at: datetime
    created_at: datetime


class AssessmentResponse(BaseModel):
    model_config = _STRICT

    assessment_id: UUID
    message_id: UUID
    job_id: UUID
    llm_execution_id: UUID | None = None
    intent: str
    suggested_urgency: str
    advisory_confidence: Decimal | None = None
    extracted_fields: dict[str, object]
    evidence_spans: list[str]
    entity_resolution: dict[str, object]
    validation_checks: dict[str, object]
    requires_review: bool
    review_reasons: list[str]
    review_status: str
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    corrected_payload: dict[str, object] | None = None
    created_at: datetime


class MessageDetailResponse(BaseModel):
    model_config = _STRICT

    message: MessageResponse
    assessments: list[AssessmentResponse]


class ReviewRequest(BaseModel):
    """Human review decision (FR-CI-08); actor comes from identity, never body."""

    model_config = _STRICT

    action: Literal["APPROVED", "REJECTED", "CORRECTED"]
    notes: str | None = None
    corrected_payload: dict[str, object] | None = None


__all__ = [
    "PROMPT_VERSION",
    "SCHEMA_VERSION",
    "AssessmentResponse",
    "CommunicationExtractionOutput",
    "DateRole",
    "Intent",
    "MentionedDate",
    "MentionedPrice",
    "MentionedQuantity",
    "MessageDetailResponse",
    "MessageResponse",
    "MessageSubmissionRequest",
    "ReviewRequest",
    "SuggestedUrgency",
]
