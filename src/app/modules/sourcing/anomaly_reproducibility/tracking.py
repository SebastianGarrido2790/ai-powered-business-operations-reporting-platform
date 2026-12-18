"""Offline opt-in MLflow tracking for ``004`` evaluation runs (SDD 005).

Governed by:
- SDD 005 FR-RP-01..FR-RP-17; AC-01..AC-11; plan sections 1.4-1.5.
- M4-D06 (local file-backed MLflow only; DVC deferred), M4-D04 gate,
  M4-D05 threshold boundary, and SDD 004 result envelopes.
- INV-003/INV-010/INV-014/INV-017: offline tooling only, no runtime coupling,
  no operational side effects, complete provenance for tracked evidence.

MLflow is imported lazily only by :class:`MlflowRunTracker`; importing this
module or the reproducibility package never imports MLflow.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Protocol

from app.modules.sourcing.anomaly import UseCase
from app.modules.sourcing.anomaly_evaluation import (
    EvaluationResult,
    EvaluationRun,
    MethodResult,
    ModelHyperparameters,
    Outcome,
)

EXPERIMENT_NAME: Final[str] = "sourcing-anomaly-evaluation"
_RUN_NAME: Final[str] = "004-anomaly-evaluation"
_REPORT_ARTIFACT_NAME: Final[str] = "evaluation_report.md"

# A multi-character URI scheme (``http:``, ``s3:``, ``file:``, ...) or a
# UNC/network path is rejected. Single-letter Windows drive paths remain valid.
_URI_SCHEME_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+:")
_UNC_PATTERN: Final[re.Pattern[str]] = re.compile(r"^(?:\\\\|//)")


class TrackingError(Exception):
    """Sanitized fail-closed tracking error."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class TrackingActivation:
    """Pure activation decision for a completed ``004`` evaluation run."""

    active: bool
    evaluated_use_cases: tuple[UseCase, ...]
    reason: str | None


@dataclass(frozen=True)
class TrackingRequest:
    """Immutable, complete tracked-run request derived from a ``004`` run."""

    gate_reference: str
    approval_date: date | None
    approved_use_cases: tuple[UseCase, ...]
    results: tuple[EvaluationResult, ...]
    dataset_id: str
    manifest_parameters_hash: str
    evaluation_version: str
    feature_contract_version: str
    seed: int
    baseline_detection_version: str
    model_name: str
    hyperparameters: ModelHyperparameters
    report: str


@dataclass(frozen=True)
class TrackingResult:
    """Reference to one completed local MLflow run."""

    run_id: str
    experiment_name: str
    store_path: Path

    def __post_init__(self) -> None:
        if not self.run_id.strip():
            raise ValueError("run_id must be non-empty")
        if not self.experiment_name.strip():
            raise ValueError("experiment_name must be non-empty")


class RunTracker(Protocol):
    """Protocol implemented by MLflow and test fake trackers."""

    def track(self, request: TrackingRequest, store_path: Path) -> TrackingResult:
        """Record one complete tracked evaluation run and return its reference."""
        ...


def determine_tracking_activation(run: EvaluationRun) -> TrackingActivation:
    """Decide whether a completed evaluation run activates tracking.

    Activation requires a recorded D-04 gate and at least one result envelope
    for a gate-approved use case that was actually evaluated (``CLEARS_THRESHOLD``
    or ``DOES_NOT_CLEAR_THRESHOLD``). Deterministic-only and not-evaluated runs
    remain closed.
    """
    approved = tuple(run.gate.approved_use_cases)
    approved_set = set(approved)
    if not run.gate.recorded:
        return TrackingActivation(
            active=False,
            evaluated_use_cases=(),
            reason="D-04 gate record is not present; deterministic-only closure.",
        )
    if not approved:
        return TrackingActivation(
            active=False,
            evaluated_use_cases=(),
            reason="No use case is approved by the recorded D-04 gate.",
        )
    evaluated_results = tuple(
        result
        for result in run.results
        if result.use_case in approved_set
        and result.approval_status == "APPROVED"
        and result.outcome is not Outcome.NOT_EVALUATED
    )
    if not evaluated_results:
        return TrackingActivation(
            active=False,
            evaluated_use_cases=(),
            reason=(
                "No D-04-approved use case produced an evaluated result envelope; "
                "deterministic-only closure."
            ),
        )
    return TrackingActivation(
        active=True,
        evaluated_use_cases=tuple(result.use_case for result in evaluated_results),
        reason=None,
    )


def build_tracking_request(run: EvaluationRun, report: str) -> TrackingRequest:
    """Build a complete immutable request from an activated evaluation run."""
    activation = determine_tracking_activation(run)
    if not activation.active:
        raise TrackingError(
            activation.reason or "Tracking is not activated for this evaluation run.",
            code="TRACKING_NOT_ACTIVATED",
        )
    provenance = run.provenance
    if provenance.hyperparameters is None:
        raise TrackingError(
            "Activated tracking requires validated canonical model hyperparameters.",
            code="TRACKING_PARAMS_MISSING",
        )
    if not run.gate.recorded or run.gate.approval_reference is None:
        raise TrackingError(
            "Activated tracking requires a recorded D-04 approval reference.",
            code="TRACKING_GATE_REFERENCE_MISSING",
        )
    if not isinstance(report, str) or not report.strip():
        raise TrackingError(
            "Activated tracking requires the rendered evaluation report artifact.",
            code="TRACKING_REPORT_MISSING",
        )

    approved = tuple(run.gate.approved_use_cases)
    approved_set = set(approved)
    results = tuple(
        result
        for result in run.results
        if result.use_case in approved_set and result.approval_status == "APPROVED"
    )
    if tuple(result.use_case for result in results) != approved:
        raise TrackingError(
            "Evaluation run does not contain one approved result envelope per approved use case.",
            code="TRACKING_RESULTS_INCOMPLETE",
        )
    return TrackingRequest(
        gate_reference=run.gate.approval_reference.strip(),
        approval_date=run.gate.approval_date,
        approved_use_cases=approved,
        results=results,
        dataset_id=provenance.dataset_id,
        manifest_parameters_hash=provenance.manifest_parameters_hash,
        evaluation_version=provenance.evaluation_version,
        feature_contract_version=provenance.feature_contract_version,
        seed=provenance.seed,
        baseline_detection_version=provenance.baseline_detection_version,
        model_name=provenance.model_name,
        hyperparameters=provenance.hyperparameters,
        report=report,
    )


def validate_local_store_path(path: Path) -> Path:
    """Accept only a local filesystem directory path for the MLflow store."""
    raw = str(path)
    if (
        not raw.strip()
        or "\x00" in raw
        or _URI_SCHEME_PATTERN.match(raw) is not None
        or _UNC_PATTERN.match(raw) is not None
    ):
        raise TrackingError(
            "Tracking store must be a local filesystem path; URI schemes and "
            "remote endpoints are not allowed.",
            code="TRACKING_STORE_INVALID",
        )
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        raise TrackingError(
            "Tracking store path could not be resolved as a local directory.",
            code="TRACKING_STORE_INVALID",
        ) from None
    if resolved.exists() and not resolved.is_dir():
        raise TrackingError(
            "Tracking store path exists but is not a directory.",
            code="TRACKING_STORE_INVALID",
        )
    return resolved


def _load_mlflow() -> Any:
    try:
        import mlflow
    except Exception:
        raise TrackingError(
            "MLflow is unavailable; install the optional 'ml' dependency group.",
            code="TRACKING_DEPENDENCY_MISSING",
        ) from None
    # MLflow 3.x gates the local file store behind this opt-out flag. The
    # adapter is defined as local file-backed only, never remote/server-based.
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    return mlflow


def _run_id_from_active_run(active_run: object) -> str:
    info = getattr(active_run, "info", None)
    run_id = getattr(info, "run_id", None)
    if not isinstance(run_id, str) or not run_id.strip():
        raise TrackingError(
            "MLflow did not return a usable run identifier.",
            code="TRACKING_RUN_ID_MISSING",
        )
    return run_id


def _mark_failed(mlflow: Any, run_id: str | None) -> None:
    """Best-effort mark of an incomplete run as failed, or delete it."""
    ended_failed = False
    try:
        mlflow.end_run(status="FAILED")
        ended_failed = True
    except Exception:
        pass
    if ended_failed or run_id is None:
        return
    try:
        tracking = getattr(mlflow, "tracking", None)
        client_class = getattr(tracking, "MlflowClient", None)
        if client_class is None:
            client_class = getattr(mlflow, "MlflowClient", None)
        if client_class is not None:
            client_class().delete_run(run_id)
    except Exception:
        pass


def _pass_fail(value: bool) -> str:
    return "pass" if value else "fail"


def _defined_status(value: Decimal | None) -> str:
    return "defined" if value is not None else "undefined"


def _date_tag(value: date | None) -> str:
    return value.isoformat() if value is not None else "not_evaluated"


def _method_fields(
    prefix: str,
    method: MethodResult,
) -> tuple[dict[str, float], dict[str, str]]:
    counts = method.counts
    metrics: dict[str, float] = {
        f"{prefix}__true_positive": float(counts.true_positive),
        f"{prefix}__false_positive": float(counts.false_positive),
        f"{prefix}__false_negative": float(counts.false_negative),
        f"{prefix}__true_negative": float(counts.true_negative),
    }
    tags: dict[str, str] = {}
    for name, value in (
        ("precision", method.metrics.precision),
        ("recall", method.metrics.recall),
        ("f1", method.metrics.f1),
    ):
        tags[f"{prefix}__{name}_status"] = _defined_status(value)
        if value is not None:
            metrics[f"{prefix}__{name}"] = float(value)
    return metrics, tags


def _logging_payload(
    request: TrackingRequest,
) -> tuple[dict[str, str], dict[str, str], dict[str, float]]:
    params: dict[str, str] = {
        "evaluation.version": request.evaluation_version,
        "evaluation.feature_contract_version": request.feature_contract_version,
        "evaluation.seed": str(request.seed),
        "gate.reference": request.gate_reference,
        "gate.approval_date": _date_tag(request.approval_date),
        "gate.approved_use_cases": ",".join(
            use_case.value for use_case in request.approved_use_cases
        ),
        "dataset.id": request.dataset_id,
        "dataset.manifest_parameters_hash": request.manifest_parameters_hash,
        "baseline.detection_version": request.baseline_detection_version,
        "model.name": request.model_name,
        "model.hyperparameters.n_estimators": str(request.hyperparameters.n_estimators),
        "model.hyperparameters.contamination": request.hyperparameters.contamination,
    }
    tags: dict[str, str] = {
        "feature": "005-ml-reproducibility",
        "evaluation.version": request.evaluation_version,
        "evaluation.feature_contract_version": request.feature_contract_version,
        "evaluation.seed": str(request.seed),
        "gate.recorded": "true",
        "gate.reference": request.gate_reference,
        "gate.approval_date": _date_tag(request.approval_date),
        "gate.approved_use_cases": ",".join(
            use_case.value for use_case in request.approved_use_cases
        ),
        "dataset.id": request.dataset_id,
        "dataset.manifest_parameters_hash": request.manifest_parameters_hash,
        "baseline.detection_version": request.baseline_detection_version,
        "model.name": request.model_name,
        "model.hyperparameters.n_estimators": str(request.hyperparameters.n_estimators),
        "model.hyperparameters.contamination": request.hyperparameters.contamination,
        "tracking.activation": "evaluated-approved-use-cases",
        "tracking.store": "local-file",
        "tracking.limitations": "synthetic-data-only;no-operational-integration",
    }
    metrics: dict[str, float] = {}

    for result in request.results:
        prefix = f"uc_{result.use_case.value}"
        tags[f"{prefix}__gate_status"] = result.approval_status
        tags[f"{prefix}__outcome"] = result.outcome.value
        tags[f"{prefix}__period_start"] = _date_tag(result.evaluated_period_start)
        tags[f"{prefix}__period_end"] = _date_tag(result.evaluated_period_end)
        tags[f"{prefix}__reason"] = result.reason if result.reason is not None else "none"
        tags[f"{prefix}__threshold_precision_at_least_baseline"] = _pass_fail(
            result.threshold_check.precision_at_least_baseline
        )
        tags[f"{prefix}__threshold_recall_at_least_baseline"] = _pass_fail(
            result.threshold_check.recall_at_least_baseline
        )
        tags[f"{prefix}__threshold_f1_uplift_at_least_5pp"] = _pass_fail(
            result.threshold_check.f1_uplift_at_least_5pp
        )
        tags[f"{prefix}__threshold_passed"] = _pass_fail(result.threshold_check.passed)
        tags[f"{prefix}__threshold_f1_uplift_status"] = _defined_status(
            result.threshold_check.f1_uplift
        )
        if result.threshold_check.f1_uplift is not None:
            metrics[f"{prefix}__threshold_f1_uplift"] = float(result.threshold_check.f1_uplift)
        metrics[f"{prefix}__evaluated_month_count"] = float(result.evaluated_month_count)
        metrics[f"{prefix}__matched_count"] = float(result.matched_count)
        metrics[f"{prefix}__exclusions__insufficient_data"] = float(
            result.exclusions.insufficient_data
        )
        metrics[f"{prefix}__exclusions__ineligible"] = float(result.exclusions.ineligible)

        for method_name, method in (
            ("baseline", result.baseline),
            ("candidate", result.candidate),
        ):
            method_metrics, method_tags = _method_fields(f"{prefix}__{method_name}", method)
            metrics.update(method_metrics)
            tags.update(method_tags)

    return params, tags, metrics


class MlflowRunTracker:
    """Local file-backed MLflow adapter; imports MLflow lazily."""

    def __init__(self, experiment_name: str = EXPERIMENT_NAME) -> None:
        if not experiment_name.strip():
            raise ValueError("experiment_name must be non-empty")
        self.experiment_name = experiment_name

    def track(self, request: TrackingRequest, store_path: Path) -> TrackingResult:
        local_store = validate_local_store_path(store_path)
        mlflow = _load_mlflow()
        run_id: str | None = None
        try:
            mlflow.set_tracking_uri(local_store.as_uri())
            mlflow.set_experiment(self.experiment_name)
            active_run = mlflow.start_run(run_name=_RUN_NAME)
            run_id = _run_id_from_active_run(active_run)
            params, tags, metrics = _logging_payload(request)
            mlflow.log_params(params)
            mlflow.set_tags(tags)
            if metrics:
                mlflow.log_metrics(metrics)
            mlflow.log_text(request.report, _REPORT_ARTIFACT_NAME)
            mlflow.end_run(status="FINISHED")
        except TrackingError:
            _mark_failed(mlflow, run_id)
            raise
        except Exception:
            _mark_failed(mlflow, run_id)
            raise TrackingError(
                "Tracked evaluation run failed and was marked incomplete; "
                "no complete run was produced.",
                code="TRACKING_RUN_FAILED",
            ) from None
        return TrackingResult(
            run_id=run_id,
            experiment_name=self.experiment_name,
            store_path=local_store,
        )


__all__ = [
    "EXPERIMENT_NAME",
    "MlflowRunTracker",
    "RunTracker",
    "TrackingActivation",
    "TrackingError",
    "TrackingRequest",
    "TrackingResult",
    "build_tracking_request",
    "determine_tracking_activation",
    "validate_local_store_path",
]
