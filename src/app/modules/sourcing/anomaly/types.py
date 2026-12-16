"""Immutable domain types for deterministic anomaly baselines.

Governed by:
- PRD MVP-12, FR-EXC-04, §7.5; M4-D02/D-02.1.
- FR-BL-01, FR-BL-13..16; AC-01, AC-07.
- INV-010: immutable, deterministic, no I/O or clock dependency.
- INV-014: results carry the evidence needed to reproduce a classification.

Observations are the business-level inputs accepted by the pure engine. They
carry no database identity beyond the caller-supplied references and are never
mutated.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from ..config.anomaly_thresholds import UseCase as UseCase


class Classification(StrEnum):
    """Deterministic classification outcome for one candidate record."""

    ANOMALY = "ANOMALY"
    NORMAL = "NORMAL"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class Severity(StrEnum):
    """Severity band derived from the standardized deviation."""

    NONE = "NONE"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class BaselineBasis(StrEnum):
    """Which sample population resolved the baseline."""

    SUPPLIER = "supplier"
    CATEGORY = "category"


ENTITY_TYPE_BY_USE_CASE: dict[UseCase, str] = {
    UseCase.PRICE_DEVIATION: "purchase_order",
    UseCase.LEAD_TIME: "delivery",
    UseCase.RESPONSE_TIME: "quote",
}


@dataclass(frozen=True)
class PriceObservation:
    """Purchase order and linked quote amounts for price deviation.

    Event date is the purchase order ordered date.
    """

    entity_id: str
    supplier_id: str
    category: str | None
    ordered_on: date | None
    po_amount: Decimal | None
    quote_amount: Decimal | None
    po_currency: str | None
    quote_currency: str | None


@dataclass(frozen=True)
class LeadTimeObservation:
    """Committed and actual delivery dates for delivery delay.

    Event date is the actual delivery date.
    """

    entity_id: str
    supplier_id: str
    category: str | None
    committed_date: date | None
    delivered_on: date | None


@dataclass(frozen=True)
class ResponseTimeObservation:
    """Requisition requested date and quote date for response time.

    Event date is the quote date.
    """

    entity_id: str
    supplier_id: str
    category: str | None
    requested_on: date | None
    quoted_on: date | None


Observation = PriceObservation | LeadTimeObservation | ResponseTimeObservation


@dataclass(frozen=True)
class BaselineEvidence:
    """Auditable baseline inputs and derived statistics for one result."""

    window_start: date
    window_end: date
    multiplier: Decimal
    minimum_samples: int
    sample_count: int
    supplier_sample_count: int
    category_sample_count: int
    mean: Decimal | None
    sample_standard_deviation: Decimal | None
    standardized_deviation: Decimal | None


@dataclass(frozen=True)
class ClassificationResult:
    """Deterministic classification result for one candidate record."""

    use_case: UseCase
    entity_type: str
    entity_id: str
    supplier_id: str
    detection_period_start: date
    detection_period_end: date
    classification: Classification
    severity: Severity
    baseline_basis: BaselineBasis | None
    baseline_value: Decimal | None
    deviation_value: Decimal | None
    baseline_sample_count: int
    evidence: BaselineEvidence
    detection_method: str
    detection_version: str
