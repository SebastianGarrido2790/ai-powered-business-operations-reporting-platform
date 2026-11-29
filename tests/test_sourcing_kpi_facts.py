"""Derived fact-field tests for SDD 002 Stage 2."""

from datetime import date

import pytest

from app.modules.sourcing.kpi.errors import KpiContractError
from app.modules.sourcing.kpi.facts import (
    delay_days,
    is_eligible,
    is_on_time,
    is_overdue,
    is_pending,
    lead_time_days,
    quote_response_days,
    require_date,
    require_int,
)
from app.modules.sourcing.kpi.types import ValidationStatus


def test_is_eligible_includes_valid_and_warning_only() -> None:
    assert is_eligible(ValidationStatus.VALID)
    assert is_eligible(ValidationStatus.WARNING)
    assert not is_eligible(ValidationStatus.QUARANTINED)


def test_is_on_time_boundary_and_none_cases() -> None:
    ordered = date(2026, 1, 1)
    committed = date(2026, 1, 15)
    assert is_on_time(committed, committed, ordered) is True
    assert is_on_time(date(2026, 1, 16), committed, ordered) is False
    assert is_on_time(None, committed, ordered) is None
    assert is_on_time(date(2025, 12, 31), committed, ordered) is None


def test_lead_time_days_and_none_cases() -> None:
    assert lead_time_days(date(2026, 1, 10), date(2026, 1, 1)) == 9
    assert lead_time_days(None, date(2026, 1, 1)) is None
    assert lead_time_days(date(2025, 12, 31), date(2026, 1, 1)) is None


def test_delay_days_clamps_early_delivery_to_zero() -> None:
    ordered = date(2026, 1, 1)
    committed = date(2026, 1, 15)
    assert delay_days(date(2026, 1, 19), committed, ordered) == 4
    assert delay_days(date(2026, 1, 10), committed, ordered) == 0
    assert delay_days(None, committed, ordered) is None


def test_pending_and_overdue_rules() -> None:
    assert is_pending("OPEN")
    assert is_pending("PARTIALLY_DELIVERED")
    assert not is_pending("CLOSED")
    assert not is_pending(None)

    cutoff = date(2026, 1, 31)
    assert is_overdue("OPEN", date(2026, 1, 30), cutoff)
    assert not is_overdue("OPEN", cutoff, cutoff)
    assert not is_overdue("CLOSED", date(2026, 1, 1), cutoff)
    assert not is_overdue("OPEN", None, cutoff)


def test_quote_response_days() -> None:
    assert quote_response_days(date(2026, 1, 5), date(2026, 1, 2)) == 3
    assert quote_response_days(date(2026, 1, 2), date(2026, 1, 5)) is None
    assert quote_response_days(None, date(2026, 1, 2)) is None


def test_type_validators_reject_wrong_types() -> None:
    with pytest.raises(KpiContractError):
        require_date(True, "requested_on")
    with pytest.raises(KpiContractError):
        require_int(True, "lead_time_days")
    assert require_date(None, "requested_on") is None
    assert require_int(None, "lead_time_days") is None
