"""Closed communication taxonomy (SDD 003 FR-CI-03)."""

from __future__ import annotations

from enum import StrEnum


class Intent(StrEnum):
    """Closed MVP intent taxonomy."""

    DELIVERY_DELAY = "delivery_delay"
    DELIVERY_CONFIRMATION = "delivery_confirmation"
    SHIPMENT_UPDATE = "shipment_update"
    PRICE_CHANGE_OR_QUOTATION = "price_change_or_quotation"
    QUANTITY_DISCREPANCY = "quantity_discrepancy"
    PO_CLARIFICATION_REQUEST = "po_clarification_request"
    GENERAL_INQUIRY = "general_inquiry"
    OTHER_UNKNOWN = "other_unknown"


class SuggestedUrgency(StrEnum):
    """Advisory urgency only; never authoritative severity (FR-CI-03)."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"
    UNKNOWN = "unknown"


__all__ = ["Intent", "SuggestedUrgency"]
