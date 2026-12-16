"""Pure in-memory facade for deterministic anomaly classification.

Governed by:
- FR-BL-13..16, FR-BL-20, FR-BL-21; AC-07, AC-09, AC-10.
- INV-010: no database, network, clock, randomness, or filesystem writes.
- INV-014: each result carries the window, counts, statistics, and catalog
  values needed to reproduce the verdict without recomputation.

The caller (`003` in future) supplies observations that already satisfy
link/reconciliation eligibility; this engine still excludes records lacking
measurable metric inputs.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from ..config.anomaly_thresholds import (
    AnomalyThresholdCatalog,
    AnomalyThresholdRule,
)
from .baseline import (
    DECIMAL_PRECISION,
    BaselineStats,
    detection_month_bounds,
    resolve_baseline,
    round_for_result,
    trailing_window,
)
from .classifier import classify_value
from .errors import AnomalyContractError
from .metrics import event_date, measure, observation_matches_use_case
from .types import (
    ENTITY_TYPE_BY_USE_CASE,
    BaselineBasis,
    BaselineEvidence,
    Classification,
    ClassificationResult,
    Observation,
    Severity,
    UseCase,
)

DETECTION_METHOD = "deterministic"


@dataclass(frozen=True)
class _EligibleSample:
    entity_id: str
    supplier_id: str
    category: str | None
    event_date: date
    metric: Decimal


def classify(
    use_case: UseCase,
    detection_month: date,
    observations: Sequence[Observation],
    catalog: AnomalyThresholdCatalog,
) -> tuple[ClassificationResult, ...]:
    """Classify every eligible candidate whose event falls in `detection_month`."""
    period_start, period_end = _validate_detection_month(detection_month)
    rule = _require_rule(catalog, use_case)

    window = trailing_window(detection_month)
    eligible = _collect_eligible(use_case, observations)
    candidates = [sample for sample in eligible if period_start <= sample.event_date <= period_end]
    history = [sample for sample in eligible if window.contains(sample.event_date)]
    candidates.sort(key=lambda sample: (sample.entity_id, sample.supplier_id, sample.event_date))

    results: list[ClassificationResult] = []
    for candidate in candidates:
        supplier_values = [
            sample.metric for sample in history if sample.supplier_id == candidate.supplier_id
        ]
        category_values = (
            [sample.metric for sample in history if sample.category == candidate.category]
            if candidate.category is not None
            else []
        )
        resolution = resolve_baseline(
            supplier_values=supplier_values,
            category_values=category_values,
            minimum_samples=rule.minimum_samples,
        )
        results.append(
            _build_result(
                use_case=use_case,
                candidate=candidate,
                period_start=period_start,
                period_end=period_end,
                rule=rule,
                catalog=catalog,
                window_start=window.start,
                window_end=window.end,
                supplier_sample_count=resolution.supplier_sample_count,
                category_sample_count=resolution.category_sample_count,
                basis=resolution.basis,
                stats=resolution.stats,
            )
        )
    return tuple(results)


def _validate_detection_month(detection_month: date) -> tuple[date, date]:
    if detection_month.day != 1:
        raise AnomalyContractError(
            code="ANOMALY_PERIOD_INVALID",
            message="Detection month must be the first day of a calendar month.",
        )
    return detection_month_bounds(detection_month)


def _require_rule(catalog: AnomalyThresholdCatalog, use_case: UseCase) -> AnomalyThresholdRule:
    try:
        return catalog.require(use_case)
    except KeyError:
        raise AnomalyContractError(
            code="ANOMALY_USE_CASE_UNSUPPORTED",
            message="The requested use case is not supported by the catalog.",
        ) from None


def _collect_eligible(
    use_case: UseCase, observations: Sequence[Observation]
) -> list[_EligibleSample]:
    eligible: list[_EligibleSample] = []
    for observation in observations:
        if not observation_matches_use_case(use_case, observation):
            raise AnomalyContractError(
                code="ANOMALY_OBSERVATION_INVALID",
                message="Observation type does not match the requested use case.",
            )
        metric = measure(use_case, observation)
        event = event_date(use_case, observation)
        if metric is None or event is None:
            continue
        eligible.append(
            _EligibleSample(
                entity_id=observation.entity_id,
                supplier_id=observation.supplier_id,
                category=observation.category,
                event_date=event,
                metric=metric,
            )
        )
    return eligible


def _build_result(
    *,
    use_case: UseCase,
    candidate: _EligibleSample,
    period_start: date,
    period_end: date,
    rule: AnomalyThresholdRule,
    catalog: AnomalyThresholdCatalog,
    window_start: date,
    window_end: date,
    supplier_sample_count: int,
    category_sample_count: int,
    basis: BaselineBasis | None,
    stats: BaselineStats | None,
) -> ClassificationResult:
    if stats is None:
        evidence = BaselineEvidence(
            window_start=window_start,
            window_end=window_end,
            multiplier=rule.multiplier,
            minimum_samples=rule.minimum_samples,
            sample_count=0,
            supplier_sample_count=supplier_sample_count,
            category_sample_count=category_sample_count,
            mean=None,
            sample_standard_deviation=None,
            standardized_deviation=None,
        )
        return ClassificationResult(
            use_case=use_case,
            entity_type=ENTITY_TYPE_BY_USE_CASE[use_case],
            entity_id=candidate.entity_id,
            supplier_id=candidate.supplier_id,
            detection_period_start=period_start,
            detection_period_end=period_end,
            classification=Classification.INSUFFICIENT_DATA,
            severity=Severity.NONE,
            baseline_basis=None,
            baseline_value=None,
            deviation_value=None,
            baseline_sample_count=0,
            evidence=evidence,
            detection_method=DETECTION_METHOD,
            detection_version=catalog.detection_version,
        )

    outcome = classify_value(
        use_case=use_case,
        value=candidate.metric,
        stats=stats,
        multiplier=rule.multiplier,
    )
    with localcontext() as ctx:
        ctx.prec = DECIMAL_PRECISION
        delta = candidate.metric - stats.mean
    evidence = BaselineEvidence(
        window_start=window_start,
        window_end=window_end,
        multiplier=rule.multiplier,
        minimum_samples=rule.minimum_samples,
        sample_count=stats.sample_count,
        supplier_sample_count=supplier_sample_count,
        category_sample_count=category_sample_count,
        mean=round_for_result(stats.mean),
        sample_standard_deviation=round_for_result(stats.sample_standard_deviation),
        standardized_deviation=(
            round_for_result(outcome.standardized_deviation)
            if outcome.standardized_deviation is not None
            else None
        ),
    )
    return ClassificationResult(
        use_case=use_case,
        entity_type=ENTITY_TYPE_BY_USE_CASE[use_case],
        entity_id=candidate.entity_id,
        supplier_id=candidate.supplier_id,
        detection_period_start=period_start,
        detection_period_end=period_end,
        classification=outcome.classification,
        severity=outcome.severity,
        baseline_basis=basis,
        baseline_value=round_for_result(stats.mean),
        deviation_value=round_for_result(delta),
        baseline_sample_count=stats.sample_count,
        evidence=evidence,
        detection_method=DETECTION_METHOD,
        detection_version=catalog.detection_version,
    )
