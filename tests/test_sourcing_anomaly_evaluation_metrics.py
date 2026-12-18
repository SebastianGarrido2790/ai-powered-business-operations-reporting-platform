"""Exact matched-set metric and D-05 threshold tests (SDD 004).

Governed by:
- SDD 004 FR-ML-10, FR-ML-11, FR-ML-12, FR-ML-13; AC-05, AC-06.
- M4-D05: precision >= baseline, recall >= baseline, and F1 uplift >= 5 pp.
- INV-010: exact Decimal comparisons before display rounding; zero
  denominators are undefined and never clear the threshold.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.modules.sourcing.anomaly_evaluation.metrics import (
    build_method_result,
    compare_to_threshold,
    compute_confusion,
    compute_metrics,
)
from app.modules.sourcing.anomaly_evaluation.types import (
    ConfusionCounts,
    MetricSet,
    ThresholdCheck,
)


def _metrics(
    precision: str | None = "0.8",
    recall: str | None = "0.5",
    f1: str | None = "0.6",
) -> MetricSet:
    return MetricSet(
        precision=None if precision is None else Decimal(precision),
        recall=None if recall is None else Decimal(recall),
        f1=None if f1 is None else Decimal(f1),
    )


def test_compute_confusion_counts_all_outcomes() -> None:
    counts = compute_confusion(
        [True, True, False, False],
        [True, False, True, False],
    )

    assert counts == ConfusionCounts(
        true_positive=1,
        false_positive=1,
        false_negative=1,
        true_negative=1,
    )
    assert counts.total == 4


def test_compute_confusion_requires_equal_length_vectors() -> None:
    with pytest.raises(ValueError):
        compute_confusion([True], [True, False])


def test_confusion_counts_reject_negative_values() -> None:
    with pytest.raises(ValueError):
        ConfusionCounts(true_positive=-1)
    with pytest.raises(ValueError):
        ConfusionCounts(false_positive=-1)
    with pytest.raises(ValueError):
        ConfusionCounts(false_negative=-1)
    with pytest.raises(ValueError):
        ConfusionCounts(true_negative=-1)


def test_perfect_predictions_have_unit_metrics() -> None:
    metrics = compute_metrics(ConfusionCounts(true_positive=2, true_negative=3))

    assert metrics.precision == Decimal(1)
    assert metrics.recall == Decimal(1)
    assert metrics.f1 == Decimal(1)


def test_zero_denominators_yield_undefined_metrics() -> None:
    empty = compute_metrics(ConfusionCounts())
    assert empty == MetricSet(precision=None, recall=None, f1=None)

    negatives_only = compute_metrics(ConfusionCounts(true_negative=5))
    assert negatives_only == MetricSet(precision=None, recall=None, f1=None)


def test_zero_predicted_positives_make_precision_undefined() -> None:
    metrics = compute_metrics(ConfusionCounts(false_negative=2))

    assert metrics.precision is None
    assert metrics.recall == Decimal(0)
    assert metrics.f1 == Decimal(0)


def test_zero_actual_positives_make_recall_undefined() -> None:
    metrics = compute_metrics(ConfusionCounts(false_positive=2))

    assert metrics.precision == Decimal(0)
    assert metrics.recall is None
    assert metrics.f1 == Decimal(0)


def test_metrics_preserve_exact_decimal_ratios() -> None:
    metrics = compute_metrics(
        ConfusionCounts(
            true_positive=1,
            false_positive=2,
            false_negative=1,
            true_negative=0,
        )
    )

    assert metrics.precision == Decimal(1) / Decimal(3)
    assert metrics.recall == Decimal(1) / Decimal(2)
    assert metrics.f1 == Decimal(2) / Decimal(5)
    assert metrics.precision != Decimal("0.3333")


def test_build_method_result_bundles_counts_and_metrics() -> None:
    counts = ConfusionCounts(true_positive=1, false_positive=1, false_negative=0, true_negative=1)

    result = build_method_result(counts)

    assert result.counts == counts
    assert result.metrics == MetricSet(
        precision=Decimal("0.5"),
        recall=Decimal(1),
        f1=Decimal("0.6666666666666666666666666667"),
    )


def test_threshold_passes_at_exact_boundaries() -> None:
    check = compare_to_threshold(
        _metrics(precision="0.8", recall="0.5", f1="0.6"),
        _metrics(precision="0.8", recall="0.5", f1="0.65"),
    )

    assert check.precision_at_least_baseline is True
    assert check.recall_at_least_baseline is True
    assert check.f1_uplift_at_least_5pp is True
    assert check.f1_uplift == Decimal("0.05")
    assert check.passed is True


def test_threshold_requires_strictly_high_enough_f1_uplift() -> None:
    check = compare_to_threshold(
        _metrics(f1="0.6"),
        _metrics(f1="0.6499"),
    )

    assert check.precision_at_least_baseline is True
    assert check.recall_at_least_baseline is True
    assert check.f1_uplift_at_least_5pp is False
    assert check.f1_uplift == Decimal("0.0499")
    assert check.passed is False


def test_threshold_rejects_precision_below_baseline() -> None:
    check = compare_to_threshold(
        _metrics(precision="0.8", recall="0.5", f1="0.6"),
        _metrics(precision="0.7999", recall="0.9", f1="0.9"),
    )

    assert check.precision_at_least_baseline is False
    assert check.recall_at_least_baseline is True
    assert check.f1_uplift_at_least_5pp is True
    assert check.passed is False


def test_threshold_rejects_recall_below_baseline() -> None:
    check = compare_to_threshold(
        _metrics(precision="0.8", recall="0.5", f1="0.6"),
        _metrics(precision="0.9", recall="0.4999", f1="0.9"),
    )

    assert check.precision_at_least_baseline is True
    assert check.recall_at_least_baseline is False
    assert check.f1_uplift_at_least_5pp is True
    assert check.passed is False


@pytest.mark.parametrize(
    ("baseline", "candidate"),
    [
        (_metrics(precision=None), _metrics(precision=None)),
        (_metrics(precision="0.8"), _metrics(precision=None)),
        (_metrics(recall="0.5"), _metrics(recall=None, f1="0.9")),
        (_metrics(f1=None), _metrics(f1="0.9")),
        (_metrics(f1="0.6"), _metrics(f1=None)),
    ],
)
def test_undefined_required_metrics_fail_closed(baseline: MetricSet, candidate: MetricSet) -> None:
    check = compare_to_threshold(baseline, candidate)

    assert check.passed is False


def test_undefined_f1_yields_no_uplift() -> None:
    check = compare_to_threshold(_metrics(f1=None), _metrics(f1="0.9"))

    assert check.f1_uplift is None
    assert check.f1_uplift_at_least_5pp is False


def test_threshold_check_requires_all_three_flags() -> None:
    assert (
        ThresholdCheck(
            precision_at_least_baseline=True,
            recall_at_least_baseline=True,
            f1_uplift_at_least_5pp=True,
            f1_uplift=Decimal("0.1"),
        ).passed
        is True
    )
    assert (
        ThresholdCheck(
            precision_at_least_baseline=True,
            recall_at_least_baseline=False,
            f1_uplift_at_least_5pp=True,
            f1_uplift=Decimal("0.1"),
        ).passed
        is False
    )
