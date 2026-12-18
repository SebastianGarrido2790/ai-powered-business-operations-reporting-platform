"""Activation, local-store, MLflow adapter, CLI, and boundary tests (SDD 005).

Governed by:
- SDD 005 FR-RP-01..FR-RP-17; AC-01..AC-11; plan sections 1.4-1.6.
- M4-D06 (local file-backed MLflow only; DVC deferred), M4-D04 gate,
  M4-D05 threshold, and SDD 004 result envelopes.
- INV-003/INV-010/INV-014/INV-017: offline opt-in tooling, no runtime
  coupling, no operational side effects, complete provenance.
"""

from __future__ import annotations

import ast
import dataclasses
import importlib.util
import json
import subprocess
import sys
from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from app.modules.sourcing import anomaly_reproducibility
from app.modules.sourcing.anomaly import UseCase
from app.modules.sourcing.anomaly_evaluation import (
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
from app.modules.sourcing.anomaly_reproducibility import (
    EXPERIMENT_NAME,
    MlflowRunTracker,
    TrackingError,
    TrackingRequest,
    TrackingResult,
    build_tracking_request,
    determine_tracking_activation,
    validate_local_store_path,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
CLI_PATH = REPO_ROOT / "evaluation" / "ml" / "evaluate_anomalies.py"
REPRODUCIBILITY_PACKAGE = (
    REPO_ROOT / "src" / "app" / "modules" / "sourcing" / "anomaly_reproducibility"
)
SHIPPED_DATASET_DIR = REPO_ROOT / "data" / "synthetic" / "generated"
SHIPPED_MANIFEST = REPO_ROOT / "data" / "synthetic" / "manifest.json"
SHIPPED_CONFIG = REPO_ROOT / "config" / "anomaly_evaluation.yaml"
SHIPPED_CATALOG = REPO_ROOT / "config" / "anomaly_thresholds.yaml"
SHIPPED_PARAMS = REPO_ROOT / "params.yaml"
REPORT = "# 004 — ML Candidate Evaluation Report\n\nSynthetic fixture report.\n"
_DEFAULT_HP = ModelHyperparameters(n_estimators=100, contamination="auto")


def _provenance(
    *,
    hyperparameters: ModelHyperparameters | None = _DEFAULT_HP,
) -> EvaluationProvenance:
    return EvaluationProvenance(
        dataset_id="synthetic-tracking-fixture",
        manifest_parameters_hash="sha256:" + "a" * 64,
        evaluation_version="1.0.0",
        feature_contract_version="1.0.0",
        seed=20261217,
        baseline_detection_version="1.0.0+1.0.0+abc123",
        model_name="isolation_forest",
        hyperparameters=hyperparameters,
    )


def _defined_result(use_case: UseCase) -> EvaluationResult:
    return EvaluationResult(
        use_case=use_case,
        approval_status="APPROVED",
        outcome=Outcome.CLEARS_THRESHOLD,
        evaluated_period_start=date(2026, 6, 1),
        evaluated_period_end=date(2026, 11, 1),
        evaluated_month_count=6,
        matched_count=3,
        exclusions=ExclusionCounts(insufficient_data=1, ineligible=2),
        baseline=MethodResult(
            counts=ConfusionCounts(true_positive=1, false_negative=1, true_negative=1),
            metrics=MetricSet(
                precision=Decimal(1),
                recall=Decimal(1) / Decimal(2),
                f1=Decimal(2) / Decimal(3),
            ),
        ),
        candidate=MethodResult(
            counts=ConfusionCounts(true_positive=2, true_negative=1),
            metrics=MetricSet(precision=Decimal(1), recall=Decimal(1), f1=Decimal(1)),
        ),
        threshold_check=ThresholdCheck(
            precision_at_least_baseline=True,
            recall_at_least_baseline=True,
            f1_uplift_at_least_5pp=True,
            f1_uplift=Decimal(1) / Decimal(3),
        ),
        reason=None,
        provenance=_provenance(),
    )


def _undefined_result(use_case: UseCase) -> EvaluationResult:
    return EvaluationResult(
        use_case=use_case,
        approval_status="APPROVED",
        outcome=Outcome.DOES_NOT_CLEAR_THRESHOLD,
        evaluated_period_start=date(2026, 6, 1),
        evaluated_period_end=date(2026, 11, 1),
        evaluated_month_count=6,
        matched_count=3,
        exclusions=ExclusionCounts(insufficient_data=0, ineligible=4),
        baseline=MethodResult(
            counts=ConfusionCounts(true_positive=1, false_negative=1, true_negative=1),
            metrics=MetricSet(
                precision=Decimal(1),
                recall=Decimal(1) / Decimal(2),
                f1=Decimal(2) / Decimal(3),
            ),
        ),
        candidate=MethodResult(
            counts=ConfusionCounts(false_negative=2, true_negative=1),
            metrics=MetricSet(precision=None, recall=Decimal(0), f1=Decimal(0)),
        ),
        threshold_check=ThresholdCheck(
            precision_at_least_baseline=False,
            recall_at_least_baseline=False,
            f1_uplift_at_least_5pp=False,
            f1_uplift=None,
        ),
        reason=None,
        provenance=_provenance(),
    )


def _not_evaluated_result(use_case: UseCase) -> EvaluationResult:
    return EvaluationResult(
        use_case=use_case,
        approval_status="APPROVED",
        outcome=Outcome.NOT_EVALUATED,
        evaluated_period_start=date(2026, 1, 1),
        evaluated_period_end=date(2026, 1, 1),
        evaluated_month_count=1,
        matched_count=0,
        exclusions=ExclusionCounts(insufficient_data=3, ineligible=0),
        baseline=MethodResult(
            counts=ConfusionCounts(),
            metrics=MetricSet(precision=None, recall=None, f1=None),
        ),
        candidate=MethodResult(
            counts=ConfusionCounts(),
            metrics=MetricSet(precision=None, recall=None, f1=None),
        ),
        threshold_check=ThresholdCheck(
            precision_at_least_baseline=False,
            recall_at_least_baseline=False,
            f1_uplift_at_least_5pp=False,
            f1_uplift=None,
        ),
        reason="Insufficient trailing-window history for candidate fitting.",
        provenance=_provenance(),
    )


def _default_results() -> tuple[EvaluationResult, ...]:
    return (
        _defined_result(UseCase.PRICE_DEVIATION),
        _undefined_result(UseCase.LEAD_TIME),
        _not_evaluated_result(UseCase.RESPONSE_TIME),
    )


def _make_run(
    *,
    results: tuple[EvaluationResult, ...] | None = None,
    approved: tuple[UseCase, ...] | None = None,
    recorded: bool = True,
    reference: str | None = "owner-decision-test-d05",
    approval_date: date | None = date(2026, 12, 17),
    hyperparameters: ModelHyperparameters | None = _DEFAULT_HP,
) -> EvaluationRun:
    raw_results = _default_results() if results is None else results
    provenance = _provenance(hyperparameters=hyperparameters)
    normalized = tuple(dataclasses.replace(result, provenance=provenance) for result in raw_results)
    approved_tuple = (
        tuple(result.use_case for result in normalized) if approved is None else approved
    )
    return EvaluationRun(
        gate=GateApproval(
            recorded=recorded,
            approval_reference=reference,
            approval_date=approval_date,
            approved_use_cases=approved_tuple,
        ),
        results=normalized,
        provenance=provenance,
    )


class FakeMlflow(ModuleType):
    """Minimal MLflow fluent-module fake capturing complete adapter calls."""

    def __init__(
        self,
        *,
        run_id: str = "fake-run-123",
        fail_on: set[str] | None = None,
    ) -> None:
        super().__init__("mlflow")
        self.run_id = run_id
        self.fail_on = set() if fail_on is None else set(fail_on)
        self.calls: list[tuple[str, Any]] = []
        self.params: dict[str, str] = {}
        self.tags: dict[str, str] = {}
        self.metrics: dict[str, float] = {}
        self.artifact_text: str | None = None
        self.artifact_file: str | None = None
        self.statuses: list[str] = []
        self.deleted_runs: list[str] = []
        self.tracking = SimpleNamespace(
            MlflowClient=lambda: SimpleNamespace(delete_run=self._delete_run)
        )

    def _maybe_fail(self, name: str) -> None:
        if name in self.fail_on:
            raise RuntimeError("SECRET_FAKE_FAILURE_DETAIL")

    def set_tracking_uri(self, uri: str) -> None:
        self.calls.append(("set_tracking_uri", uri))
        self._maybe_fail("set_tracking_uri")

    def set_experiment(self, experiment_name: str) -> None:
        self.calls.append(("set_experiment", experiment_name))
        self._maybe_fail("set_experiment")

    def start_run(self, **kwargs: Any) -> object:
        self.calls.append(("start_run", kwargs))
        self._maybe_fail("start_run")
        return SimpleNamespace(info=SimpleNamespace(run_id=self.run_id))

    def log_params(self, params: dict[str, str]) -> None:
        self.calls.append(("log_params", dict(params)))
        self._maybe_fail("log_params")
        self.params.update(params)

    def set_tags(self, tags: dict[str, str]) -> None:
        self.calls.append(("set_tags", dict(tags)))
        self._maybe_fail("set_tags")
        self.tags.update(tags)

    def log_metrics(self, metrics: dict[str, float]) -> None:
        self.calls.append(("log_metrics", dict(metrics)))
        self._maybe_fail("log_metrics")
        self.metrics.update(metrics)

    def log_text(self, text: str, artifact_file: str) -> None:
        self.calls.append(("log_text", (text, artifact_file)))
        self._maybe_fail("log_text")
        self.artifact_text = text
        self.artifact_file = artifact_file

    def end_run(self, status: str = "FINISHED") -> None:
        self.calls.append(("end_run", status))
        if f"end_run:{status}" in self.fail_on:
            raise RuntimeError("SECRET_END_RUN_FAILURE")
        self.statuses.append(status)

    def _delete_run(self, run_id: str) -> None:
        self.calls.append(("delete_run", run_id))
        self.deleted_runs.append(run_id)


class RecordingTracker:
    """Fake RunTracker for CLI tests; never imports MLflow."""

    def __init__(
        self,
        *,
        run_id: str = "run-fake-001",
        error: TrackingError | None = None,
    ) -> None:
        self.run_id = run_id
        self.error = error
        self.calls: list[tuple[TrackingRequest, Path]] = []

    def track(self, request: TrackingRequest, store_path: Path) -> TrackingResult:
        self.calls.append((request, store_path))
        if self.error is not None:
            raise self.error
        return TrackingResult(
            run_id=self.run_id,
            experiment_name=EXPERIMENT_NAME,
            store_path=store_path,
        )


class StubModel:
    """Label-free deterministic candidate model used by CLI parity tests."""

    def __init__(self) -> None:
        self.fit_calls = 0
        self.predict_calls = 0

    def fit(
        self,
        rows: Any,
        hyperparameters: ModelHyperparameters,
        seed: int,
    ) -> None:
        del hyperparameters, seed
        self.fit_calls += 1
        tuple(rows)

    def predict(self, rows: Any) -> tuple[bool, ...]:
        self.predict_calls += 1
        return tuple(False for _ in rows)


def _load_cli() -> ModuleType:
    spec = importlib.util.spec_from_file_location("evaluate_anomalies_cli_tracking", CLI_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Activation predicate and immutable request contract
# ---------------------------------------------------------------------------


def test_activation_requires_recorded_gate_and_evaluated_approved_result() -> None:
    run = _make_run()

    activation = determine_tracking_activation(run)

    assert activation.active is True
    assert activation.reason is None
    assert activation.evaluated_use_cases == (
        UseCase.PRICE_DEVIATION,
        UseCase.LEAD_TIME,
    )


def test_unrecorded_gate_stays_closed() -> None:
    run = _make_run(recorded=False, reference=None, approval_date=None)

    activation = determine_tracking_activation(run)

    assert activation.active is False
    assert activation.evaluated_use_cases == ()
    assert activation.reason is not None
    assert "not present" in activation.reason


def test_recorded_gate_with_no_approved_use_case_stays_closed() -> None:
    run = _make_run(approved=(), results=())

    activation = determine_tracking_activation(run)

    assert activation.active is False
    assert activation.evaluated_use_cases == ()
    assert activation.reason == "No use case is approved by the recorded D-04 gate."


def test_approved_but_only_not_evaluated_results_stays_closed() -> None:
    run = _make_run(
        results=(_not_evaluated_result(UseCase.LEAD_TIME),),
        approved=(UseCase.LEAD_TIME,),
    )

    activation = determine_tracking_activation(run)

    assert activation.active is False
    assert activation.evaluated_use_cases == ()
    assert activation.reason is not None
    assert "No D-04-approved use case produced an evaluated result envelope" in activation.reason


def test_build_request_rejects_inactive_runs() -> None:
    run = _make_run(approved=(), results=())

    with pytest.raises(TrackingError) as excinfo:
        build_tracking_request(run, REPORT)

    assert excinfo.value.code == "TRACKING_NOT_ACTIVATED"


def test_build_request_requires_complete_provenance_and_report() -> None:
    with pytest.raises(TrackingError) as excinfo:
        build_tracking_request(_make_run(hyperparameters=None), REPORT)
    assert excinfo.value.code == "TRACKING_PARAMS_MISSING"

    with pytest.raises(TrackingError) as excinfo:
        build_tracking_request(_make_run(reference=None), REPORT)
    assert excinfo.value.code == "TRACKING_GATE_REFERENCE_MISSING"

    with pytest.raises(TrackingError) as excinfo:
        build_tracking_request(_make_run(), "  ")
    assert excinfo.value.code == "TRACKING_REPORT_MISSING"


def test_build_request_rejects_incomplete_approved_results() -> None:
    run = _make_run(
        results=(_defined_result(UseCase.PRICE_DEVIATION),),
        approved=(UseCase.PRICE_DEVIATION, UseCase.LEAD_TIME),
    )

    with pytest.raises(TrackingError) as excinfo:
        build_tracking_request(run, REPORT)

    assert excinfo.value.code == "TRACKING_RESULTS_INCOMPLETE"


def test_build_request_captures_complete_provenance_and_is_immutable() -> None:
    run = _make_run()

    request = build_tracking_request(run, REPORT)

    assert request.gate_reference == "owner-decision-test-d05"
    assert request.approval_date == date(2026, 12, 17)
    assert request.approved_use_cases == (
        UseCase.PRICE_DEVIATION,
        UseCase.LEAD_TIME,
        UseCase.RESPONSE_TIME,
    )
    assert request.results == run.results
    assert request.dataset_id == "synthetic-tracking-fixture"
    assert request.manifest_parameters_hash == "sha256:" + "a" * 64
    assert request.evaluation_version == "1.0.0"
    assert request.feature_contract_version == "1.0.0"
    assert request.seed == 20261217
    assert request.baseline_detection_version == "1.0.0+1.0.0+abc123"
    assert request.model_name == "isolation_forest"
    assert request.hyperparameters == _DEFAULT_HP
    assert request.report == REPORT

    with pytest.raises(FrozenInstanceError):
        request.__setattr__("seed", 1)


# ---------------------------------------------------------------------------
# Local store guard
# ---------------------------------------------------------------------------


def test_local_store_accepts_nonexistent_and_existing_local_directories(
    tmp_path: Path,
) -> None:
    nested = tmp_path / "nested" / "mlruns"
    existing = tmp_path / "existing-mlruns"
    existing.mkdir()

    assert validate_local_store_path(nested) == nested.resolve()
    assert validate_local_store_path(existing) == existing.resolve()
    assert nested.exists() is False


@pytest.mark.parametrize(
    "raw_path",
    [
        "http://example.com/mlruns",
        "https://example.com/mlruns",
        "file:///tmp/mlruns",
        "s3://bucket/mlruns",
        "gs://bucket/mlruns",
        "sqlite:///mlflow.db",
        "postgresql://host/db",
        "mlflow://host:5000",
        "//server/share/mlruns",
        "\\\\server\\share\\mlruns",
    ],
)
def test_local_store_rejects_remote_uris_and_network_paths(
    raw_path: str,
) -> None:
    with pytest.raises(TrackingError) as excinfo:
        validate_local_store_path(Path(raw_path))

    assert excinfo.value.code == "TRACKING_STORE_INVALID"
    assert raw_path not in excinfo.value.message


def test_local_store_rejects_existing_file(tmp_path: Path) -> None:
    blocker = tmp_path / "mlruns"
    blocker.write_text("not a directory", encoding="utf-8")

    with pytest.raises(TrackingError) as excinfo:
        validate_local_store_path(blocker)

    assert excinfo.value.code == "TRACKING_STORE_INVALID"
    assert str(tmp_path) not in excinfo.value.message


# ---------------------------------------------------------------------------
# MLflow adapter logging, undefined metrics, and fail-closed cleanup
# ---------------------------------------------------------------------------


def test_mlflow_adapter_logs_complete_local_run_without_fabricating_undefined_metrics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeMlflow()
    monkeypatch.setitem(sys.modules, "mlflow", fake)
    request = build_tracking_request(_make_run(), REPORT)
    store = tmp_path / "mlruns"
    tracker = MlflowRunTracker()

    result = tracker.track(request, store)

    assert result == TrackingResult(
        run_id="fake-run-123",
        experiment_name=EXPERIMENT_NAME,
        store_path=store.resolve(),
    )
    assert [name for name, _ in fake.calls] == [
        "set_tracking_uri",
        "set_experiment",
        "start_run",
        "log_params",
        "set_tags",
        "log_metrics",
        "log_text",
        "end_run",
    ]
    assert fake.calls[0][1] == store.resolve().as_uri()
    assert fake.calls[1][1] == EXPERIMENT_NAME
    assert fake.calls[2][1] == {"run_name": "004-anomaly-evaluation"}
    assert fake.calls[7][1] == "FINISHED"
    assert fake.statuses == ["FINISHED"]
    assert fake.artifact_text == REPORT
    assert fake.artifact_file == "evaluation_report.md"
    assert store.exists() is False

    assert fake.params["evaluation.version"] == "1.0.0"
    assert fake.params["evaluation.feature_contract_version"] == "1.0.0"
    assert fake.params["evaluation.seed"] == "20261217"
    assert fake.params["gate.reference"] == "owner-decision-test-d05"
    assert fake.params["gate.approval_date"] == "2026-12-17"
    assert fake.params["gate.approved_use_cases"] == ("price_deviation,lead_time,response_time")
    assert fake.params["dataset.id"] == "synthetic-tracking-fixture"
    assert fake.params["dataset.manifest_parameters_hash"] == "sha256:" + "a" * 64
    assert fake.params["baseline.detection_version"] == "1.0.0+1.0.0+abc123"
    assert fake.params["model.name"] == "isolation_forest"
    assert fake.params["model.hyperparameters.n_estimators"] == "100"
    assert fake.params["model.hyperparameters.contamination"] == "auto"

    assert fake.tags["feature"] == "005-ml-reproducibility"
    assert fake.tags["tracking.store"] == "local-file"
    assert fake.tags["tracking.limitations"] == ("synthetic-data-only;no-operational-integration")
    assert fake.tags["uc_price_deviation__outcome"] == "CLEARS_THRESHOLD"
    assert fake.tags["uc_price_deviation__threshold_passed"] == "pass"
    assert fake.tags["uc_price_deviation__candidate__precision_status"] == "defined"
    assert fake.metrics["uc_price_deviation__baseline__true_positive"] == 1.0
    assert fake.metrics["uc_price_deviation__baseline__false_positive"] == 0.0
    assert fake.metrics["uc_price_deviation__baseline__false_negative"] == 1.0
    assert fake.metrics["uc_price_deviation__baseline__true_negative"] == 1.0
    assert fake.metrics["uc_price_deviation__baseline__precision"] == 1.0
    assert fake.metrics["uc_price_deviation__baseline__recall"] == 0.5
    assert fake.metrics["uc_price_deviation__baseline__f1"] == pytest.approx(2.0 / 3.0)
    assert fake.metrics["uc_price_deviation__candidate__precision"] == 1.0
    assert fake.metrics["uc_price_deviation__candidate__recall"] == 1.0
    assert fake.metrics["uc_price_deviation__candidate__f1"] == 1.0
    assert fake.metrics["uc_price_deviation__threshold_f1_uplift"] == pytest.approx(1.0 / 3.0)
    assert fake.metrics["uc_price_deviation__evaluated_month_count"] == 6.0
    assert fake.metrics["uc_price_deviation__matched_count"] == 3.0
    assert fake.metrics["uc_price_deviation__exclusions__insufficient_data"] == 1.0
    assert fake.metrics["uc_price_deviation__exclusions__ineligible"] == 2.0

    assert fake.tags["uc_lead_time__outcome"] == "DOES_NOT_CLEAR_THRESHOLD"
    assert fake.tags["uc_lead_time__threshold_passed"] == "fail"
    assert fake.tags["uc_lead_time__candidate__precision_status"] == "undefined"
    assert fake.tags["uc_lead_time__candidate__recall_status"] == "defined"
    assert fake.tags["uc_lead_time__candidate__f1_status"] == "defined"
    assert fake.tags["uc_lead_time__threshold_f1_uplift_status"] == "undefined"
    assert "uc_lead_time__candidate__precision" not in fake.metrics
    assert fake.metrics["uc_lead_time__candidate__recall"] == 0.0
    assert fake.metrics["uc_lead_time__candidate__f1"] == 0.0
    assert "uc_lead_time__threshold_f1_uplift" not in fake.metrics

    assert fake.tags["uc_response_time__outcome"] == "NOT_EVALUATED"
    assert fake.tags["uc_response_time__reason"] == (
        "Insufficient trailing-window history for candidate fitting."
    )
    assert fake.tags["uc_response_time__baseline__precision_status"] == "undefined"
    assert fake.tags["uc_response_time__candidate__precision_status"] == "undefined"
    assert "uc_response_time__candidate__precision" not in fake.metrics
    assert fake.metrics["uc_response_time__baseline__true_positive"] == 0.0

    logged_values = [
        str(value)
        for name, payload in fake.calls
        if name != "set_tracking_uri"
        for value in (
            payload.values()
            if isinstance(payload, dict)
            else payload
            if isinstance(payload, (list, tuple))
            else [payload]
        )
    ]
    assert "SECRET_FAKE_FAILURE_DETAIL" not in " ".join(logged_values)
    assert "password" not in " ".join(logged_values).lower()
    assert "token" not in " ".join(logged_values).lower()


def test_missing_mlflow_dependency_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(sys.modules, "mlflow", None)
    request = build_tracking_request(_make_run(), REPORT)

    with pytest.raises(TrackingError) as excinfo:
        MlflowRunTracker().track(request, tmp_path / "mlruns")

    assert excinfo.value.code == "TRACKING_DEPENDENCY_MISSING"
    assert "Traceback" not in str(excinfo.value)
    assert (tmp_path / "mlruns").exists() is False


@pytest.mark.parametrize(
    ("fail_on", "expected_code"),
    [
        ({"start_run"}, "TRACKING_RUN_FAILED"),
        ({"log_params"}, "TRACKING_RUN_FAILED"),
        ({"set_tags"}, "TRACKING_RUN_FAILED"),
        ({"log_metrics"}, "TRACKING_RUN_FAILED"),
        ({"log_text"}, "TRACKING_RUN_FAILED"),
        ({"end_run:FINISHED"}, "TRACKING_RUN_FAILED"),
    ],
)
def test_adapter_failure_marks_run_failed_and_sanitizes_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fail_on: set[str],
    expected_code: str,
) -> None:
    fake = FakeMlflow(fail_on=fail_on)
    monkeypatch.setitem(sys.modules, "mlflow", fake)
    request = build_tracking_request(_make_run(), REPORT)

    with pytest.raises(TrackingError) as excinfo:
        MlflowRunTracker().track(request, tmp_path / "mlruns")

    assert excinfo.value.code == expected_code
    assert "SECRET_FAKE_FAILURE_DETAIL" not in excinfo.value.message
    assert "SECRET_END_RUN_FAILURE" not in excinfo.value.message
    assert "Traceback" not in str(excinfo.value)
    assert fake.statuses == ["FAILED"]
    assert "FINISHED" not in fake.statuses
    assert any(call == ("end_run", "FAILED") for call in fake.calls)
    assert fake.deleted_runs == []


def test_adapter_falls_back_to_delete_when_marking_failed_is_impossible(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeMlflow(fail_on={"log_metrics", "end_run:FAILED"})
    monkeypatch.setitem(sys.modules, "mlflow", fake)
    request = build_tracking_request(_make_run(), REPORT)

    with pytest.raises(TrackingError) as excinfo:
        MlflowRunTracker().track(request, tmp_path / "mlruns")

    assert excinfo.value.code == "TRACKING_RUN_FAILED"
    assert fake.deleted_runs == ["fake-run-123"]
    assert fake.statuses == []


def test_adapter_rejects_missing_run_identifier_and_marks_failed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeMlflow(run_id="")
    monkeypatch.setitem(sys.modules, "mlflow", fake)
    request = build_tracking_request(_make_run(), REPORT)

    with pytest.raises(TrackingError) as excinfo:
        MlflowRunTracker().track(request, tmp_path / "mlruns")

    assert excinfo.value.code == "TRACKING_RUN_ID_MISSING"
    assert fake.statuses == ["FAILED"]


# ---------------------------------------------------------------------------
# CLI opt-in behavior, parity, closure, and sanitized failure
# ---------------------------------------------------------------------------


def test_cli_tracked_and_untracked_reports_are_identical(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli = _load_cli()
    monkeypatch.setattr(cli, "IsolationForestModel", StubModel)
    tracker = RecordingTracker(run_id="run-parity-001")
    monkeypatch.setattr(anomaly_reproducibility, "MlflowRunTracker", lambda: tracker)

    untracked_exit = cli.main([])
    untracked = capsys.readouterr()
    assert tracker.calls == []
    tracked_exit = cli.main(["--track"])
    tracked = capsys.readouterr()

    assert untracked_exit == 0
    assert tracked_exit == 0
    assert untracked.err == ""
    assert tracked.err == ""
    assert len(tracker.calls) == 1
    request, store_path = tracker.calls[0]
    assert store_path == cli._ROOT / "mlruns"
    assert store_path.name == "mlruns"
    assert untracked.out == request.report + "\n"
    assert tracked.out == untracked.out + "MLflow run ID: run-parity-001\n"
    assert "MLflow run ID" not in untracked.out
    assert request.dataset_id == "synthetic-m4-reference"
    assert request.hyperparameters == _DEFAULT_HP
    assert request.approved_use_cases == (
        UseCase.PRICE_DEVIATION,
        UseCase.LEAD_TIME,
        UseCase.RESPONSE_TIME,
    )
    assert len(request.results) == 3


def test_cli_tracked_report_file_prints_only_run_identifier(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli = _load_cli()
    monkeypatch.setattr(cli, "IsolationForestModel", StubModel)
    tracker = RecordingTracker(run_id="run-report-file-001")
    monkeypatch.setattr(anomaly_reproducibility, "MlflowRunTracker", lambda: tracker)
    report_path = tmp_path / "evaluation_report.md"

    exit_code = cli.main(["--track", "--report", str(report_path)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    assert captured.out == "MLflow run ID: run-report-file-001\n"
    assert report_path.read_text(encoding="utf-8") == tracker.calls[0][0].report


def test_cli_track_closure_does_not_call_adapter_or_mlflow_or_create_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli = _load_cli()
    monkeypatch.setattr(cli, "_ROOT", tmp_path)
    gate = tmp_path / "empty_gate.json"
    gate.write_text(
        json.dumps(
            {
                "approval_reference": "owner-decision-test-empty",
                "approval_date": "2026-12-17",
                "approved_use_cases": [],
            }
        ),
        encoding="utf-8",
    )

    def bomb() -> Any:
        raise AssertionError("MlflowRunTracker must not be constructed for closure")

    monkeypatch.setattr(anomaly_reproducibility, "MlflowRunTracker", bomb)
    monkeypatch.setitem(sys.modules, "mlflow", None)

    exit_code = cli.main(
        [
            "--track",
            "--dataset-dir",
            str(SHIPPED_DATASET_DIR),
            "--manifest",
            str(SHIPPED_MANIFEST),
            "--config",
            str(SHIPPED_CONFIG),
            "--gate",
            str(gate),
            "--catalog",
            str(SHIPPED_CATALOG),
            "--params",
            str(SHIPPED_PARAMS),
        ]
    )
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""
    assert "## Deterministic-only closure" in captured.out
    assert (
        "Tracking not activated: No use case is approved by the recorded D-04 gate. "
        "No MLflow run was created."
    ) in captured.out
    assert "MLflow run ID:" not in captured.out
    assert (tmp_path / "mlruns").exists() is False


def test_cli_tracking_failure_is_nonzero_sanitized_and_has_no_run_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli = _load_cli()
    monkeypatch.setattr(cli, "IsolationForestModel", StubModel)
    failing = RecordingTracker(
        error=TrackingError(
            "Tracked evaluation run failed and was marked incomplete; "
            "no complete run was produced.",
            code="TRACKING_RUN_FAILED",
        )
    )
    monkeypatch.setattr(anomaly_reproducibility, "MlflowRunTracker", lambda: failing)
    report_path = tmp_path / "report.md"

    exit_code = cli.main(["--track", "--report", str(report_path)])
    captured = capsys.readouterr()

    assert exit_code == 2
    assert captured.out == ""
    assert "error: TRACKING_RUN_FAILED:" in captured.err
    assert "SECRET_FAKE_FAILURE_DETAIL" not in captured.err
    assert "Traceback" not in captured.err
    assert "MLflow run ID" not in captured.out
    assert "MLflow run ID" not in captured.err
    assert len(failing.calls) == 1
    assert report_path.is_file()


# ---------------------------------------------------------------------------
# Optional real MLflow adapter test
# ---------------------------------------------------------------------------


def test_real_mlflow_adapter_records_local_run_artifact_and_metadata(
    tmp_path: Path,
) -> None:
    mlflow: Any = pytest.importorskip("mlflow")
    request = build_tracking_request(_make_run(), REPORT)
    store = tmp_path / "mlruns"

    result = MlflowRunTracker().track(request, store)

    assert result.run_id
    assert result.experiment_name == EXPERIMENT_NAME
    assert result.store_path == store.resolve()
    assert store.is_dir()
    client = mlflow.tracking.MlflowClient(tracking_uri=store.resolve().as_uri())
    recorded = client.get_run(result.run_id)
    assert recorded.info.status == "FINISHED"
    assert recorded.data.params["evaluation.seed"] == "20261217"
    assert recorded.data.params["model.hyperparameters.n_estimators"] == "100"
    assert recorded.data.params["dataset.id"] == "synthetic-tracking-fixture"
    assert recorded.data.tags["uc_price_deviation__outcome"] == "CLEARS_THRESHOLD"
    assert recorded.data.tags["uc_lead_time__candidate__precision_status"] == "undefined"
    assert "uc_lead_time__candidate__precision" not in recorded.data.metrics
    assert recorded.data.metrics["uc_price_deviation__candidate__f1"] == 1.0
    downloaded = Path(
        client.download_artifacts(
            result.run_id,
            "evaluation_report.md",
            dst_path=str(tmp_path / "downloaded"),
        )
    )
    assert downloaded.read_text(encoding="utf-8") == REPORT
    assert not (store / "models").exists()


# ---------------------------------------------------------------------------
# Static boundaries, import isolation, and ignored local store
# ---------------------------------------------------------------------------


def test_importing_reproducibility_package_does_not_import_mlflow_or_write_store(
    tmp_path: Path,
) -> None:
    code = (
        "import sys\n"
        "from app.modules.sourcing import anomaly_reproducibility\n"
        "assert 'mlflow' not in sys.modules, 'MLflow imported eagerly'\n"
        "print(anomaly_reproducibility.EXPERIMENT_NAME)\n"
    )

    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )

    assert completed.stdout.strip() == EXPERIMENT_NAME
    assert completed.stderr == ""
    assert list(tmp_path.iterdir()) == []


def _imported_roots(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            roots.add(node.module.split(".")[0])
    return roots


def test_runtime_and_evaluation_sources_do_not_import_reproducibility_or_mlflow() -> None:
    offenders: list[Path] = []
    for path in (REPO_ROOT / "src" / "app").rglob("*.py"):
        if REPRODUCIBILITY_PACKAGE in path.parents:
            continue
        text = path.read_text(encoding="utf-8")
        roots = _imported_roots(path)
        if (
            "anomaly_reproducibility" in text
            or "mlflow" in roots
            or "mlflow" in {root.lower() for root in roots}
        ):
            offenders.append(path)
    assert offenders == []


def test_reproducibility_sources_and_cli_only_lazy_import_mlflow() -> None:
    forbidden_top_level = {
        "mlflow",
        "dvc",
        "sqlalchemy",
        "asyncpg",
        "psycopg",
        "fastapi",
        "httpx",
        "requests",
        "socket",
        "urllib",
        "subprocess",
        "random",
        "time",
        "sklearn",
        "pandas",
        "numpy",
    }
    forbidden_any = {
        "dvc",
        "sqlalchemy",
        "asyncpg",
        "psycopg",
        "httpx",
        "requests",
        "socket",
        "urllib",
        "subprocess",
    }
    paths = list(REPRODUCIBILITY_PACKAGE.glob("*.py")) + [CLI_PATH]
    mlflow_import_nodes: list[ast.Import | ast.ImportFrom] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        top_level: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                top_level.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                top_level.add(node.module.split(".")[0])
        assert top_level.isdisjoint(forbidden_top_level), path
        for walked in ast.walk(tree):
            if isinstance(walked, ast.Import):
                names = {alias.name.split(".")[0] for alias in walked.names}
            elif isinstance(walked, ast.ImportFrom) and walked.module is not None:
                names = {walked.module.split(".")[0]}
            else:
                names = set()
            assert names.isdisjoint(forbidden_any), path
            if "mlflow" in names:
                assert isinstance(walked, (ast.Import, ast.ImportFrom))
                mlflow_import_nodes.append(walked)
        source = path.read_text(encoding="utf-8")
        for forbidden_call in ("log_model", "register_model", "register_model_version"):
            assert forbidden_call not in source, path
    assert len(mlflow_import_nodes) == 1


def test_gitignore_keeps_local_mlflow_store_and_database_untracked() -> None:
    lines = {
        line.strip() for line in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    }

    assert "mlruns/" in lines
    assert "mlflow.db" in lines
