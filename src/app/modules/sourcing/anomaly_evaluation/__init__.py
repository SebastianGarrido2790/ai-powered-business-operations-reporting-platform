"""Public exports for offline ML candidate evaluation (SDD 004).

This package is ML/evaluation-only: it is not imported by runtime API, worker,
or module registration paths and it introduces no operational integration.
"""

from .baseline import classify_month, is_matched_classification
from .config import (
    EvaluationConfig,
    EvaluationConfigError,
    EvaluationDataError,
    EvaluationError,
    EvaluationGateError,
    EvaluationModelError,
    EvaluationProtocolError,
    load_d04_gate,
    load_evaluation_config,
    load_model_hyperparameters,
)
from .dataset import SyntheticDataset, load_synthetic_dataset
from .evaluator import (
    UseCasePreflight,
    detect_evaluation_months,
    evaluate,
    preflight_evaluability,
)
from .metrics import (
    build_method_result,
    compare_to_threshold,
    compute_confusion,
    compute_metrics,
)
from .model import (
    MODEL_NAME,
    CandidateModel,
    FeatureRow,
    IsolationForestModel,
    build_feature_rows,
)
from .report import render_report
from .types import (
    ConfusionCounts,
    EvaluationProvenance,
    EvaluationResult,
    EvaluationRun,
    ExclusionCounts,
    GateApproval,
    MethodResult,
    MetricSet,
    ModelHyperparameters,
    Outcome,
    ThresholdCheck,
)

__all__ = [
    "MODEL_NAME",
    "CandidateModel",
    "ConfusionCounts",
    "EvaluationConfig",
    "EvaluationConfigError",
    "EvaluationDataError",
    "EvaluationError",
    "EvaluationGateError",
    "EvaluationModelError",
    "EvaluationProvenance",
    "EvaluationProtocolError",
    "EvaluationResult",
    "EvaluationRun",
    "ExclusionCounts",
    "FeatureRow",
    "GateApproval",
    "IsolationForestModel",
    "MethodResult",
    "MetricSet",
    "ModelHyperparameters",
    "Outcome",
    "SyntheticDataset",
    "ThresholdCheck",
    "UseCasePreflight",
    "build_feature_rows",
    "build_method_result",
    "classify_month",
    "compare_to_threshold",
    "compute_confusion",
    "compute_metrics",
    "detect_evaluation_months",
    "evaluate",
    "is_matched_classification",
    "load_d04_gate",
    "load_evaluation_config",
    "load_model_hyperparameters",
    "load_synthetic_dataset",
    "preflight_evaluability",
    "render_report",
]
