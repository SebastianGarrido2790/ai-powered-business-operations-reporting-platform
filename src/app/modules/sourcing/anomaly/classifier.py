"""Pure deterministic threshold, severity, and zero-SD classification.

Governed by:
- FR-BL-09..12; AC-04, AC-05, AC-06; spec §4.2.
- INV-010: no config file reads, persistence, or mutation.

Classification uses unquantized statistics; published rounding is applied by
the caller only after the verdict is decided.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext

from .baseline import DECIMAL_PRECISION, BaselineStats
from .types import Classification, Severity, UseCase

_ZERO = Decimal(0)
_LOW_BAND = Decimal("1.5")
_MEDIUM_BAND = Decimal("2")


@dataclass(frozen=True)
class ClassificationOutcome:
    """Classification verdict with the unquantized standardized deviation."""

    classification: Classification
    severity: Severity
    standardized_deviation: Decimal | None


def classify_value(
    *,
    use_case: UseCase,
    value: Decimal,
    stats: BaselineStats,
    multiplier: Decimal,
) -> ClassificationOutcome:
    """Apply direction, strict threshold, severity bands, and zero-SD rules."""
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        delta = value - stats.mean
        standard_deviation = stats.sample_standard_deviation
        if standard_deviation == _ZERO:
            if delta == _ZERO:
                return ClassificationOutcome(
                    classification=Classification.NORMAL,
                    severity=Severity.NONE,
                    standardized_deviation=None,
                )
            return ClassificationOutcome(
                classification=Classification.INSUFFICIENT_DATA,
                severity=Severity.NONE,
                standardized_deviation=None,
            )

        z = delta / standard_deviation
        magnitude = abs(z) if use_case is UseCase.PRICE_DEVIATION else z
        if magnitude <= multiplier:
            return ClassificationOutcome(
                classification=Classification.NORMAL,
                severity=Severity.NONE,
                standardized_deviation=z,
            )

        if magnitude <= multiplier * _LOW_BAND:
            severity = Severity.LOW
        elif magnitude <= multiplier * _MEDIUM_BAND:
            severity = Severity.MEDIUM
        else:
            severity = Severity.HIGH
        return ClassificationOutcome(
            classification=Classification.ANOMALY,
            severity=severity,
            standardized_deviation=z,
        )
