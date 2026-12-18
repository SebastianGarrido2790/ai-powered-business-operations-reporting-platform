"""Offline rolling evaluation orchestrator for approved use cases.

Governed by:
- SDD 004 FR-ML-01..FR-ML-18; AC-01..AC-10; plan sections 1.5-1.8.
- M4-D04 gate, M4-D05 threshold, M4-D06 boundary with 005.
- INV-003/INV-010/INV-011/INV-014: baseline remains authoritative, model output
  is a probabilistic signal only, no operational side effects or persistence.

The evaluator reads declared inputs only, fits one candidate per approved use
case and detection month on that month's trailing 12-month window without
labels or detection-month records, scores baseline and candidate on the same
matched records, and returns immutable result envelopes.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from app.modules.sourcing.anomaly import (
    Classification,
    Observation,
    UseCase,
    detection_month_bounds,
    event_date,
    measure,
    trailing_window,
)
from app.modules.sourcing.anomaly_runtime.extraction import ExtractedObservation
from app.modules.sourcing.config.anomaly_thresholds import AnomalyThresholdCatalog

from .baseline import classify_month, is_matched_classification
from .config import EvaluationConfig, EvaluationProtocolError
from .dataset import SyntheticDataset
from .metrics import build_method_result, compare_to_threshold, compute_confusion
from .model import MODEL_NAME, CandidateModel, build_feature_rows
from .types import (
    ConfusionCounts,
    EvaluationProvenance,
    EvaluationResult,
    EvaluationRun,
    ExclusionCounts,
    GateApproval,
    ModelHyperparameters,
    Outcome,
    ThresholdCheck,
)


@dataclass(frozen=True)
class UseCasePreflight:
    """Evaluability result for one D-04-approved use case."""

    use_case: UseCase
    detection_months: tuple[date, ...]
    matched_count: int
    insufficient_data_count: int
    history_row_count: int
    evaluable: bool
    reason: str | None


def preflight_evaluability(
    *,
    gate_use_cases: Sequence[UseCase],
    dataset: SyntheticDataset,
    catalog: AnomalyThresholdCatalog,
) -> tuple[UseCasePreflight, ...]:
    """Check evaluability using dataset/label and baseline adapters only."""
    return tuple(_preflight_use_case(use_case, dataset, catalog) for use_case in gate_use_cases)


def _preflight_use_case(
    use_case: UseCase,
    dataset: SyntheticDataset,
    catalog: AnomalyThresholdCatalog,
) -> UseCasePreflight:
    detection_months = detect_evaluation_months(dataset, use_case)
    matched_count = 0
    insufficient_data_count = 0
    history_row_count = 0
    for month in detection_months:
        extracted = dataset.extract(month)
        observations = _observations_for(use_case, extracted.for_use_case(use_case))
        history = _history_observations(use_case, observations, month)
        history_row_count = max(history_row_count, len(history))
        results = classify_month(
            use_case=use_case,
            detection_month=month,
            observations=observations,
            catalog=catalog,
        )
        matched_count += sum(1 for result in results if is_matched_classification(result))
        insufficient_data_count += sum(
            1 for result in results if result.classification is Classification.INSUFFICIENT_DATA
        )
    if not detection_months:
        return UseCasePreflight(
            use_case=use_case,
            detection_months=(),
            matched_count=0,
            insufficient_data_count=0,
            history_row_count=0,
            evaluable=False,
            reason=(
                "No detection month has a full trailing 12-month history and eligible "
                "candidate record."
            ),
        )
    if matched_count == 0:
        return UseCasePreflight(
            use_case=use_case,
            detection_months=detection_months,
            matched_count=0,
            insufficient_data_count=insufficient_data_count,
            history_row_count=history_row_count,
            evaluable=False,
            reason=(
                "No matched eligible labelled record with a resolved deterministic classification."
            ),
        )
    if history_row_count == 0:
        return UseCasePreflight(
            use_case=use_case,
            detection_months=detection_months,
            matched_count=matched_count,
            insufficient_data_count=insufficient_data_count,
            history_row_count=0,
            evaluable=False,
            reason="No eligible trailing-window record is available for candidate fitting.",
        )
    return UseCasePreflight(
        use_case=use_case,
        detection_months=detection_months,
        matched_count=matched_count,
        insufficient_data_count=insufficient_data_count,
        history_row_count=history_row_count,
        evaluable=True,
        reason=None,
    )


def detect_evaluation_months(
    dataset: SyntheticDataset,
    use_case: UseCase,
) -> tuple[date, ...]:
    """Return history months with a full prior 12 months and eligible candidates."""
    months = dataset.history_months
    if len(months) <= 12:
        return ()
    detection_months: list[date] = []
    for month in months[12:]:
        extracted = dataset.extract(month)
        observations = _observations_for(use_case, extracted.for_use_case(use_case))
        bounds = detection_month_bounds(month)
        if any(_observation_in_bounds(use_case, obs, bounds) for obs in observations):
            detection_months.append(month)
    return tuple(detection_months)


def evaluate(
    *,
    config: EvaluationConfig,
    gate_use_cases: Sequence[UseCase],
    gate_recorded: bool,
    approval_reference: str | None,
    approval_date: date | None,
    dataset: SyntheticDataset,
    catalog: AnomalyThresholdCatalog,
    model: CandidateModel | None = None,
    hyperparameters: ModelHyperparameters | None = None,
) -> EvaluationRun:
    """Evaluate approved use cases or produce the deterministic-only closure."""
    gate = GateApproval(
        recorded=gate_recorded,
        approval_reference=approval_reference,
        approval_date=approval_date,
        approved_use_cases=tuple(gate_use_cases),
    )
    if not gate.approved_use_cases:
        return EvaluationRun(
            gate=gate,
            results=(),
            provenance=_provenance(
                config=config,
                dataset=dataset,
                catalog=catalog,
                hyperparameters=None,
            ),
        )

    preflights = {
        preflight.use_case: preflight
        for preflight in preflight_evaluability(
            gate_use_cases=gate.approved_use_cases,
            dataset=dataset,
            catalog=catalog,
        )
    }
    if not any(preflight.evaluable for preflight in preflights.values()):
        provenance = _provenance(
            config=config,
            dataset=dataset,
            catalog=catalog,
            hyperparameters=None,
        )
        not_evaluated_results = tuple(
            _not_evaluated_result(
                use_case=use_case,
                dataset=dataset,
                provenance=provenance,
                detection_months=preflights[use_case].detection_months,
                matched_count=0,
                insufficient_data_count=preflights[use_case].insufficient_data_count,
                reason=preflights[use_case].reason or "Approved use case is not evaluable.",
            )
            for use_case in gate.approved_use_cases
        )
        return EvaluationRun(gate=gate, results=not_evaluated_results, provenance=provenance)

    if hyperparameters is None:
        raise EvaluationProtocolError(
            "Approved evaluable use cases require validated canonical model hyperparameters.",
            code="EVALUATION_PROTOCOL_PARAMS_MISSING",
        )
    if model is None:
        raise EvaluationProtocolError(
            "Approved evaluable use cases require a candidate model adapter.",
            code="EVALUATION_PROTOCOL_MODEL_MISSING",
        )
    provenance = _provenance(
        config=config,
        dataset=dataset,
        catalog=catalog,
        hyperparameters=hyperparameters,
    )
    results: list[EvaluationResult] = []
    for use_case in gate.approved_use_cases:
        preflight = preflights[use_case]
        if not preflight.evaluable:
            results.append(
                _not_evaluated_result(
                    use_case=use_case,
                    dataset=dataset,
                    provenance=provenance,
                    detection_months=preflight.detection_months,
                    matched_count=0,
                    insufficient_data_count=preflight.insufficient_data_count,
                    reason=preflight.reason or "Approved use case is not evaluable.",
                )
            )
            continue
        results.append(
            _evaluate_use_case(
                use_case=use_case,
                config=config,
                dataset=dataset,
                catalog=catalog,
                model=model,
                hyperparameters=hyperparameters,
                provenance=provenance,
            )
        )
    return EvaluationRun(gate=gate, results=tuple(results), provenance=provenance)


def _evaluate_use_case(
    *,
    use_case: UseCase,
    config: EvaluationConfig,
    dataset: SyntheticDataset,
    catalog: AnomalyThresholdCatalog,
    model: CandidateModel,
    hyperparameters: ModelHyperparameters,
    provenance: EvaluationProvenance,
) -> EvaluationResult:
    detection_months = detect_evaluation_months(dataset, use_case)
    ineligible = dataset.ineligible_exclusions(use_case)
    if not detection_months:
        return _not_evaluated_result(
            use_case=use_case,
            dataset=dataset,
            provenance=provenance,
            detection_months=(),
            matched_count=0,
            insufficient_data_count=0,
            reason=(
                "No detection month has a full trailing 12-month history and eligible "
                "candidate record."
            ),
        )

    actual: list[bool] = []
    baseline_predicted: list[bool] = []
    candidate_predicted: list[bool] = []
    insufficient_data_count = 0
    evaluated_months: list[date] = []
    usable_months: list[date] = []

    for month in detection_months:
        extracted = dataset.extract(month)
        observations = _observations_for(use_case, extracted.for_use_case(use_case))
        history = _history_observations(use_case, observations, month)
        target = _target_observations(use_case, observations, month)
        results = classify_month(
            use_case=use_case,
            detection_month=month,
            observations=observations,
            catalog=catalog,
        )
        insufficient_data_count += sum(
            1 for result in results if result.classification is Classification.INSUFFICIENT_DATA
        )
        matched_results = [result for result in results if is_matched_classification(result)]
        if not matched_results:
            continue
        if not history:
            raise EvaluationProtocolError(
                "Baseline matched records without eligible trailing-window history.",
                code="EVALUATION_PROTOCOL_HISTORY_MISSING",
            )

        history_features = build_feature_rows(use_case, history, history)
        target_features = build_feature_rows(use_case, history, target)
        if not history_features or not target_features:
            raise EvaluationProtocolError(
                "Candidate feature construction produced no rows for a matched month.",
                code="EVALUATION_PROTOCOL_FEATURE_EMPTY",
            )
        model.fit(history_features, hyperparameters, config.seed)
        predictions = model.predict(target_features)
        if len(predictions) != len(target_features):
            raise EvaluationProtocolError(
                "Candidate model returned a prediction count that does not align with rows.",
                code="EVALUATION_PROTOCOL_PREDICTION_MISMATCH",
            )
        prediction_by_entity = {
            row.entity_id: prediction
            for row, prediction in zip(target_features, predictions, strict=True)
        }

        for result in matched_results:
            if result.entity_id not in prediction_by_entity:
                raise EvaluationProtocolError(
                    "Candidate model has no prediction for a matched baseline record.",
                    code="EVALUATION_PROTOCOL_PREDICTION_MISMATCH",
                )
            actual.append(dataset.label_for(use_case, result.entity_id))
            baseline_predicted.append(result.classification is Classification.ANOMALY)
            candidate_predicted.append(prediction_by_entity[result.entity_id])
        evaluated_months.append(month)
        usable_months.append(month)

    if not actual:
        return _not_evaluated_result(
            use_case=use_case,
            dataset=dataset,
            provenance=provenance,
            detection_months=tuple(evaluated_months),
            matched_count=0,
            insufficient_data_count=insufficient_data_count,
            reason=(
                "No matched eligible labelled record with a resolved deterministic classification."
            ),
        )

    baseline_counts = compute_confusion(actual, baseline_predicted)
    candidate_counts = compute_confusion(actual, candidate_predicted)
    baseline = build_method_result(baseline_counts)
    candidate = build_method_result(candidate_counts)
    threshold = compare_to_threshold(baseline.metrics, candidate.metrics)
    outcome = Outcome.CLEARS_THRESHOLD if threshold.passed else Outcome.DOES_NOT_CLEAR_THRESHOLD
    return EvaluationResult(
        use_case=use_case,
        approval_status="APPROVED",
        outcome=outcome,
        evaluated_period_start=usable_months[0],
        evaluated_period_end=usable_months[-1],
        evaluated_month_count=len(usable_months),
        matched_count=len(actual),
        exclusions=ExclusionCounts(
            insufficient_data=insufficient_data_count,
            ineligible=ineligible,
        ),
        baseline=baseline,
        candidate=candidate,
        threshold_check=threshold,
        reason=None,
        provenance=provenance,
    )


def _not_evaluated_result(
    *,
    use_case: UseCase,
    dataset: SyntheticDataset,
    provenance: EvaluationProvenance,
    detection_months: Sequence[date],
    matched_count: int,
    insufficient_data_count: int,
    reason: str,
) -> EvaluationResult:
    empty = build_method_result(ConfusionCounts())
    threshold = ThresholdCheck(
        precision_at_least_baseline=False,
        recall_at_least_baseline=False,
        f1_uplift_at_least_5pp=False,
        f1_uplift=None,
    )
    return EvaluationResult(
        use_case=use_case,
        approval_status="APPROVED",
        outcome=Outcome.NOT_EVALUATED,
        evaluated_period_start=detection_months[0] if detection_months else None,
        evaluated_period_end=detection_months[-1] if detection_months else None,
        evaluated_month_count=len(detection_months),
        matched_count=matched_count,
        exclusions=ExclusionCounts(
            insufficient_data=insufficient_data_count,
            ineligible=dataset.ineligible_exclusions(use_case),
        ),
        baseline=empty,
        candidate=empty,
        threshold_check=threshold,
        reason=reason,
        provenance=provenance,
    )


def _observations_for(
    use_case: UseCase,
    extracted: Sequence[object],
) -> tuple[Observation, ...]:
    del use_case
    observations: list[Observation] = []
    for item in extracted:
        if isinstance(item, ExtractedObservation):
            observations.append(item.observation)
    return tuple(observations)


def _history_observations(
    use_case: UseCase,
    observations: Sequence[Observation],
    detection_month: date,
) -> tuple[Observation, ...]:
    window = trailing_window(detection_month)
    return tuple(
        observation
        for observation in observations
        if (event := event_date(use_case, observation)) is not None
        and window.contains(event)
        and measure(use_case, observation) is not None
    )


def _target_observations(
    use_case: UseCase,
    observations: Sequence[Observation],
    detection_month: date,
) -> tuple[Observation, ...]:
    bounds = detection_month_bounds(detection_month)
    return tuple(
        observation
        for observation in observations
        if _observation_in_bounds(use_case, observation, bounds)
    )


def _observation_in_bounds(
    use_case: UseCase,
    observation: Observation,
    bounds: tuple[date, date],
) -> bool:
    event = event_date(use_case, observation)
    return (
        event is not None
        and bounds[0] <= event <= bounds[1]
        and measure(use_case, observation) is not None
    )


def _provenance(
    *,
    config: EvaluationConfig,
    dataset: SyntheticDataset,
    catalog: AnomalyThresholdCatalog,
    hyperparameters: ModelHyperparameters | None,
) -> EvaluationProvenance:
    return EvaluationProvenance(
        dataset_id=dataset.dataset_id,
        manifest_parameters_hash=dataset.manifest_parameters_hash,
        evaluation_version=config.evaluation_version,
        feature_contract_version=config.feature_contract_version,
        seed=config.seed,
        baseline_detection_version=catalog.detection_version,
        model_name=MODEL_NAME,
        hyperparameters=hyperparameters,
    )


__all__ = [
    "UseCasePreflight",
    "detect_evaluation_months",
    "evaluate",
    "preflight_evaluability",
]
