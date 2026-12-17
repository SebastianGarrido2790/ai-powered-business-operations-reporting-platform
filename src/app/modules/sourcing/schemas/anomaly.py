"""Pydantic request and response models for anomaly detection and signals."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

UseCaseValue = Literal["price_deviation", "lead_time", "response_time"]
EntityTypeValue = Literal["purchase_order", "quote", "delivery"]
ClassificationValue = Literal["ANOMALY", "NORMAL", "INSUFFICIENT_DATA"]
SeverityValue = Literal["HIGH", "MEDIUM", "LOW", "NONE"]
BaselineBasisValue = Literal["supplier", "category", "global"]


class AnomalyDetectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=255)
    detection_period: str

    @field_validator("detection_period")
    @classmethod
    def validate_detection_period(cls, value: str) -> str:
        if len(value) != 7 or value[4] != "-":
            raise ValueError("detection_period must be YYYY-MM.")
        year, month = value[:4], value[5:]
        if not (year.isdigit() and month.isdigit()):
            raise ValueError("detection_period must be YYYY-MM.")
        if not 1 <= int(month) <= 12:
            raise ValueError("detection_period must be YYYY-MM.")
        date(int(year), int(month), 1)
        return value


class AnomalyDetectionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: uuid.UUID
    job_status: str
    created: bool
    detection_period: date
    correlation_id: str | None


class AnomalySignalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    signal_id: uuid.UUID
    use_case: UseCaseValue
    entity_type: EntityTypeValue
    entity_id: uuid.UUID
    supplier_id: uuid.UUID
    detection_period: date
    detected_at: datetime
    classification: ClassificationValue
    severity: SeverityValue
    deviation_value: Decimal | None
    baseline_value: Decimal | None
    baseline_basis: BaselineBasisValue | None
    detection_method: str
    detection_version: str
    evidence: dict[str, Any]
    suppressed: bool


class AnomalySignalPageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AnomalySignalResponse]
    limit: int
    offset: int
    has_more: bool


__all__ = [
    "AnomalyDetectionRequest",
    "AnomalyDetectionResponse",
    "AnomalySignalPageResponse",
    "AnomalySignalResponse",
    "BaselineBasisValue",
    "ClassificationValue",
    "EntityTypeValue",
    "SeverityValue",
    "UseCaseValue",
]
