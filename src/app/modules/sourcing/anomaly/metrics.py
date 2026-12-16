"""Pure use-case measures and input eligibility for anomaly baselines.

Governed by:
- FR-BL-01..03; AC-01; spec §4.1.
- INV-010: exact Decimal arithmetic, no floats, no conversion or defaults.

Each function returns either a Decimal metric or `None` when the observation
lacks a required input. No classification or baseline logic belongs here.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext

from .types import (
    LeadTimeObservation,
    Observation,
    PriceObservation,
    ResponseTimeObservation,
    UseCase,
)

DECIMAL_PRECISION = 28


def price_deviation(observation: PriceObservation) -> Decimal | None:
    """Return `(PO amount − quote amount) / quote amount` when measurable."""
    if observation.po_amount is None or observation.quote_amount is None:
        return None
    if observation.quote_amount == 0:
        return None
    if observation.po_currency is None or observation.quote_currency is None:
        return None
    if observation.po_currency != observation.quote_currency:
        return None
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        return (observation.po_amount - observation.quote_amount) / observation.quote_amount


def delivery_delay_days(observation: LeadTimeObservation) -> Decimal | None:
    """Return `actual delivery date − committed date` in days."""
    if observation.committed_date is None or observation.delivered_on is None:
        return None
    return Decimal((observation.delivered_on - observation.committed_date).days)


def response_days(observation: ResponseTimeObservation) -> Decimal | None:
    """Return `quoted date − requested date` in days."""
    if observation.requested_on is None or observation.quoted_on is None:
        return None
    return Decimal((observation.quoted_on - observation.requested_on).days)


def event_date(use_case: UseCase, observation: Observation) -> date | None:
    """Return the observation event date that assigns it to a calendar month."""
    if use_case is UseCase.PRICE_DEVIATION:
        if isinstance(observation, PriceObservation):
            return observation.ordered_on
        return None
    if use_case is UseCase.LEAD_TIME:
        if isinstance(observation, LeadTimeObservation):
            return observation.delivered_on
        return None
    if isinstance(observation, ResponseTimeObservation):
        return observation.quoted_on
    return None


def measure(use_case: UseCase, observation: Observation) -> Decimal | None:
    """Dispatch to the measure for `use_case`; reject mismatched observation types."""
    if use_case is UseCase.PRICE_DEVIATION:
        if not isinstance(observation, PriceObservation):
            return None
        return price_deviation(observation)
    if use_case is UseCase.LEAD_TIME:
        if not isinstance(observation, LeadTimeObservation):
            return None
        return delivery_delay_days(observation)
    if not isinstance(observation, ResponseTimeObservation):
        return None
    return response_days(observation)


def observation_matches_use_case(use_case: UseCase, observation: Observation) -> bool:
    """Return whether `observation` is the typed record for `use_case`."""
    if use_case is UseCase.PRICE_DEVIATION:
        return isinstance(observation, PriceObservation)
    if use_case is UseCase.LEAD_TIME:
        return isinstance(observation, LeadTimeObservation)
    return isinstance(observation, ResponseTimeObservation)
