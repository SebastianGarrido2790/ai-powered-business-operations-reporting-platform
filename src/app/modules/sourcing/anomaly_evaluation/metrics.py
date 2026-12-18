"""Exact matched-set metrics and the approved D-05 threshold verdict.

Governed by:
- SDD 004 FR-ML-08..FR-ML-13; AC-04..AC-06; plan section 1.6.
- M4-D05: precision >= baseline precision, recall >= baseline recall, and F1
  uplift >= 5 percentage points are all required.
- INV-010: exact Decimal ratios compared before any display rounding; a zero
  denominator is reported as undefined and never clears the threshold.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, localcontext

from .types import ConfusionCounts, MethodResult, MetricSet, ThresholdCheck

DECIMAL_PRECISION = 28
_F1_UPLIFT = Decimal("0.05")
_ZERO = Decimal(0)
_TWO = Decimal(2)


def compute_confusion(
    actual: Sequence[bool],
    predicted: Sequence[bool],
) -> ConfusionCounts:
    """Count TP/FP/FN/TN from aligned Boolean vectors."""
    if len(actual) != len(predicted):
        raise ValueError("actual and predicted vectors must have equal length")
    tp = fp = fn = tn = 0
    for truth, guess in zip(actual, predicted, strict=True):
        if truth and guess:
            tp += 1
        elif not truth and guess:
            fp += 1
        elif truth and not guess:
            fn += 1
        else:
            tn += 1
    return ConfusionCounts(
        true_positive=tp,
        false_positive=fp,
        false_negative=fn,
        true_negative=tn,
    )


def compute_metrics(counts: ConfusionCounts) -> MetricSet:
    """Compute exact precision, recall, and F1; undefined denominators yield None."""
    tp = Decimal(counts.true_positive)
    fp = Decimal(counts.false_positive)
    fn = Decimal(counts.false_negative)
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        precision = _ratio(tp, tp + fp)
        recall = _ratio(tp, tp + fn)
        f1 = _ratio(_TWO * tp, _TWO * tp + fp + fn)
    return MetricSet(precision=precision, recall=recall, f1=f1)


def build_method_result(counts: ConfusionCounts) -> MethodResult:
    """Bundle confusion counts with their exact metrics."""
    return MethodResult(counts=counts, metrics=compute_metrics(counts))


def compare_to_threshold(baseline: MetricSet, candidate: MetricSet) -> ThresholdCheck:
    """Apply the exact D-05 comparison; undefined required metrics fail closed."""
    precision_ok = (
        baseline.precision is not None
        and candidate.precision is not None
        and candidate.precision >= baseline.precision
    )
    recall_ok = (
        baseline.recall is not None
        and candidate.recall is not None
        and candidate.recall >= baseline.recall
    )
    f1_uplift = (
        candidate.f1 - baseline.f1 if baseline.f1 is not None and candidate.f1 is not None else None
    )
    f1_ok = f1_uplift is not None and f1_uplift >= _F1_UPLIFT
    return ThresholdCheck(
        precision_at_least_baseline=precision_ok,
        recall_at_least_baseline=recall_ok,
        f1_uplift_at_least_5pp=f1_ok,
        f1_uplift=f1_uplift,
    )


def _ratio(numerator: Decimal, denominator: Decimal) -> Decimal | None:
    if denominator == _ZERO:
        return None
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        return numerator / denominator


__all__ = [
    "build_method_result",
    "compare_to_threshold",
    "compute_confusion",
    "compute_metrics",
]
