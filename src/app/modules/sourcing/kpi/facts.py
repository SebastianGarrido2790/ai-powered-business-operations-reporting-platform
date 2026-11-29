"""Derived fact fields — pure helpers returning None for ineligible rows.

Governed by:
- SDD 002 §8.2: is_on_time, lead_time_days, delay_days, is_pending, is_overdue,
  quote_response_days.
- SDD 003 may persist these; it must not re-derive them.
- INV-010: deterministic, testable business rules.
"""

from __future__ import annotations

from datetime import date

from .errors import KpiContractError
from .types import ValidationStatus


def is_eligible(validation_status: ValidationStatus) -> bool:
    """VALID and WARNING rows are eligible; QUARANTINED are not."""
    return validation_status in {ValidationStatus.VALID, ValidationStatus.WARNING}


def is_on_time(
    delivered_on: date | None,
    committed_delivery_date: date | None,
    ordered_on: date | None,
) -> bool | None:
    """True when delivered_on <= committed_delivery_date; None when not eligible."""
    if delivered_on is None or committed_delivery_date is None or ordered_on is None:
        return None
    if delivered_on < ordered_on:
        return None
    return delivered_on <= committed_delivery_date


def lead_time_days(delivered_on: date | None, ordered_on: date | None) -> int | None:
    """delivered_on - ordered_on for eligible deliveries; None otherwise."""
    if delivered_on is None or ordered_on is None:
        return None
    delta = (delivered_on - ordered_on).days
    return delta if delta >= 0 else None


def delay_days(
    delivered_on: date | None,
    committed_delivery_date: date | None,
    ordered_on: date | None,
) -> int | None:
    """max(delivered_on - committed_delivery_date, 0) for eligible deliveries; else None."""
    if delivered_on is None or committed_delivery_date is None or ordered_on is None:
        return None
    if delivered_on < ordered_on:
        return None
    return max((delivered_on - committed_delivery_date).days, 0)


def is_pending(status: str | None) -> bool:
    """True when PO status is OPEN or PARTIALLY_DELIVERED."""
    return status in {"OPEN", "PARTIALLY_DELIVERED"}


def is_overdue(
    status: str | None,
    committed_delivery_date: date | None,
    cutoff_date: date,
) -> bool:
    """True when the PO is pending and committed_delivery_date < cutoff_date."""
    if not is_pending(status) or committed_delivery_date is None:
        return False
    return committed_delivery_date < cutoff_date


def quote_response_days(quoted_on: date | None, requested_on: date | None) -> int | None:
    """quoted_on - requested_on for eligible quotes; None otherwise."""
    if quoted_on is None or requested_on is None:
        return None
    delta = (quoted_on - requested_on).days
    return delta if delta >= 0 else None


def require_date(value: object, field_name: str) -> date | None:
    """Type-check a date field; raise KpiContractError for wrong types."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, date):
        raise KpiContractError(
            code="KPI_INVALID_DATE_TYPE",
            message=f"Field {field_name!r} must be a date or None; got {type(value).__name__}.",
        )
    return value


def require_int(value: object, field_name: str) -> int | None:
    """Type-check an integer field rejecting bools; raise KpiContractError otherwise."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise KpiContractError(
            code="KPI_INVALID_INTEGER_TYPE",
            message=f"Field {field_name!r} must be an integer or None; got {type(value).__name__}.",
        )
    return value
