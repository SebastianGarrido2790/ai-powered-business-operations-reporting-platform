"""Trailing 12-calendar-month baseline windows and sample statistics.

Governed by:
- FR-BL-04..08, FR-BL-14; AC-02, AC-03; spec §4.3.
- INV-010: pure, deterministic Decimal arithmetic; no clock or I/O.

The window excludes the detection month. Resolution prefers the supplier
sample and falls back to the candidate's category only below the configured
minimum sample count. No global fallback exists.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext

from .types import BaselineBasis

DECIMAL_PRECISION = 28
PUBLISHED_QUANTUM = Decimal("0.000001")
_ZERO = Decimal(0)


@dataclass(frozen=True)
class TrailingWindow:
    """Inclusive date range of the baseline window."""

    start: date
    end: date

    def contains(self, value: date) -> bool:
        return self.start <= value <= self.end


@dataclass(frozen=True)
class BaselineStats:
    """Mean and sample standard deviation over a resolved baseline sample."""

    mean: Decimal
    sample_standard_deviation: Decimal
    sample_count: int


@dataclass(frozen=True)
class BaselineResolution:
    """Baseline resolution outcome with both candidate population counts."""

    basis: BaselineBasis | None
    stats: BaselineStats | None
    supplier_sample_count: int
    category_sample_count: int


def round_for_result(value: Decimal) -> Decimal:
    """Round a derived value deterministically for published result fields."""
    return value.quantize(PUBLISHED_QUANTUM, rounding="ROUND_HALF_UP")


def detection_month_bounds(detection_month: date) -> tuple[date, date]:
    """Return the inclusive first and last day of a first-of-month date."""
    start = date(detection_month.year, detection_month.month, 1)
    if detection_month.month == 12:
        following = date(detection_month.year + 1, 1, 1)
    else:
        following = date(detection_month.year, detection_month.month + 1, 1)
    return start, following - timedelta(days=1)


def trailing_window(detection_month: date) -> TrailingWindow:
    """Return the 12 calendar months immediately before `detection_month`."""
    start, _ = detection_month_bounds(detection_month)
    previous_year = start.year - 1
    window_start = date(previous_year, start.month, 1)
    return TrailingWindow(start=window_start, end=start - timedelta(days=1))


def compute_statistics(values: Sequence[Decimal]) -> BaselineStats:
    """Compute mean and sample standard deviation (n − 1) with explicit precision."""
    count = len(values)
    if count < 2:
        raise ValueError("baseline statistics require at least two samples")
    denominator = Decimal(count)
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        mean = sum(values, _ZERO) / denominator
        squared = sum(((value - mean) ** 2 for value in values), _ZERO)
        variance = squared / Decimal(count - 1)
        standard_deviation = variance.sqrt()
        return BaselineStats(
            mean=mean,
            sample_standard_deviation=standard_deviation,
            sample_count=count,
        )


def resolve_baseline(
    *,
    supplier_values: Sequence[Decimal],
    category_values: Sequence[Decimal],
    minimum_samples: int,
) -> BaselineResolution:
    """Resolve supplier → category → insufficient baseline statistics."""
    supplier_count = len(supplier_values)
    category_count = len(category_values)
    if supplier_count >= minimum_samples:
        return BaselineResolution(
            basis=BaselineBasis.SUPPLIER,
            stats=compute_statistics(supplier_values),
            supplier_sample_count=supplier_count,
            category_sample_count=category_count,
        )
    if category_count >= minimum_samples:
        return BaselineResolution(
            basis=BaselineBasis.CATEGORY,
            stats=compute_statistics(category_values),
            supplier_sample_count=supplier_count,
            category_sample_count=category_count,
        )
    return BaselineResolution(
        basis=None,
        stats=None,
        supplier_sample_count=supplier_count,
        category_sample_count=category_count,
    )
