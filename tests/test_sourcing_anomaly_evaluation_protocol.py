"""Rolling evaluation protocol, report, CLI, and boundary tests (SDD 004).

Governed by:
- SDD 004 FR-ML-01..FR-ML-18; AC-01..AC-10; plan sections 1.5-1.8.
- M4-D04 gate, M4-D05 threshold, M4-D06 boundary with 005.
- INV-003/INV-010/INV-011/INV-014/INV-017: baseline remains authoritative,
  deterministic evaluation, no leakage, no runtime coupling or side effects.
"""

from __future__ import annotations

import ast
import csv
import importlib.util
import json
import sys
import tomllib
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest
import yaml  # type: ignore[import-untyped]

from app.modules.sourcing.anomaly import (
    LeadTimeObservation,
    UseCase,
    classify,
    load_anomaly_threshold_catalog,
)
from app.modules.sourcing.anomaly_evaluation import (
    EvaluationConfig,
    EvaluationConfigError,
    EvaluationModelError,
    EvaluationProtocolError,
    EvaluationRun,
    FeatureRow,
    IsolationForestModel,
    ModelHyperparameters,
    Outcome,
    build_feature_rows,
    classify_month,
    evaluate,
    is_matched_classification,
    load_d04_gate,
    load_evaluation_config,
    load_model_hyperparameters,
    load_synthetic_dataset,
    preflight_evaluability,
    render_report,
)
from app.modules.sourcing.anomaly_evaluation.model import CandidateModel

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIPPED_CONFIG = REPO_ROOT / "config" / "anomaly_evaluation.yaml"
SHIPPED_PARAMS = REPO_ROOT / "params.yaml"
CLI_PATH = REPO_ROOT / "evaluation" / "ml" / "evaluate_anomalies.py"
EVALUATION_PACKAGE = REPO_ROOT / "src" / "app" / "modules" / "sourcing" / "anomaly_evaluation"
REPRODUCIBILITY_PACKAGE = (
    REPO_ROOT / "src" / "app" / "modules" / "sourcing" / "anomaly_reproducibility"
)
PYPROJECT = REPO_ROOT / "pyproject.toml"

_TS = "2026-01-01T00:00:00+00:00"
_HISTORY_IDS = tuple(f"d-{index:03d}" for index in range(1, 25))
_DETECTION_IDS = ("d-025", "d-026", "d-027")
_POSITIVE_IDS = {"d-025", "d-026"}

_CSV_HEADERS: dict[str, tuple[str, ...]] = {
    "suppliers.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "name",
        "country",
        "category",
    ),
    "requisitions.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "requisition_no",
        "supplier_code",
        "requested_on",
        "needed_by",
        "status",
    ),
    "quotes.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "quote_no",
        "requisition_no",
        "supplier_code",
        "quoted_on",
        "amount",
        "currency",
        "valid_until",
    ),
    "purchase_orders.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "po_number",
        "requisition_no",
        "supplier_code",
        "ordered_on",
        "committed_delivery_date",
        "amount",
        "currency",
        "status",
    ),
    "deliveries.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "delivery_no",
        "po_number",
        "delivered_on",
        "quantity",
        "unit",
    ),
}


def _base_row(**values: str) -> dict[str, str]:
    row = {"source_timestamp": _TS, "data_origin": "synthetic"}
    row.update(values)
    return row


def _protocol_rows() -> dict[str, list[dict[str, str]]]:
    suppliers = [
        _base_row(
            record_id="SUP-REC-1",
            name="Supplier One",
            country="ES",
            category="CAT-A",
        )
    ]
    requisitions = [
        _base_row(
            record_id="REQ-REC-1",
            requisition_no="REQ-1",
            supplier_code="SUP-REC-1",
            requested_on="2025-01-02",
            needed_by="2025-12-31",
            status="APPROVED",
        )
    ]
    quotes: list[dict[str, str]] = []
    purchase_orders: list[dict[str, str]] = []
    deliveries: list[dict[str, str]] = []

    entries: list[tuple[int, date, int]] = []
    number = 0
    for month in range(1, 13):
        number += 1
        entries.append((number, date(2025, month, 10), 1))
        number += 1
        entries.append((number, date(2025, month, 20), 3))
    entries.extend(
        [
            (25, date(2026, 1, 10), 10),
            (26, date(2026, 1, 20), 4),
            (27, date(2026, 1, 25), 2),
        ]
    )

    for number, delivered_on, delay in entries:
        ordered_on = delivered_on - timedelta(days=20)
        committed_on = delivered_on - timedelta(days=delay)
        purchase_orders.append(
            _base_row(
                record_id=f"po-rec-{number:03d}",
                po_number=f"PO-{number:03d}",
                requisition_no="REQ-1",
                supplier_code="SUP-REC-1",
                ordered_on=ordered_on.isoformat(),
                committed_delivery_date=committed_on.isoformat(),
                amount="100",
                currency="USD",
                status="CLOSED",
            )
        )
        deliveries.append(
            _base_row(
                record_id=f"d-{number:03d}",
                delivery_no=f"DLV-{number:03d}",
                po_number=f"PO-{number:03d}",
                delivered_on=delivered_on.isoformat(),
                quantity="1",
                unit="EA",
            )
        )
    return {
        "suppliers.csv": suppliers,
        "requisitions.csv": requisitions,
        "quotes.csv": quotes,
        "purchase_orders.csv": purchase_orders,
        "deliveries.csv": deliveries,
    }


def _write_protocol_dataset(tmp_path: Path) -> tuple[Path, Path]:
    rows = _protocol_rows()
    dataset_dir = tmp_path / "generated"
    dataset_dir.mkdir()
    for filename, headers in _CSV_HEADERS.items():
        with (dataset_dir / filename).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers)
            writer.writeheader()
            for row in rows[filename]:
                writer.writerow({header: row.get(header, "") for header in headers})
    anomalies = [
        {
            "use_case": "lead_time",
            "entity": "delivery",
            "key": "DLV-025",
            "magnitude": "strong",
            "severity": "HIGH",
            "metric": "delay_days",
            "supplier_code": "SUP-1",
        },
        {
            "use_case": "lead_time",
            "entity": "delivery",
            "key": "DLV-026",
            "magnitude": "subtle",
            "severity": "MEDIUM",
            "metric": "delay_days",
            "supplier_code": "SUP-1",
        },
    ]
    manifest = {
        "schema_version": "5",
        "dataset_id": "synthetic-protocol-001",
        "source_id": "synthetic",
        "synthetic_prefix": "SYN",
        "parameters_hash": "b" * 64,
        "parameters": {
            "period_start": "2025-01",
            "period_end": "2026-01",
            "seed": 20261214,
        },
        "counts": {
            "supplier": len(rows["suppliers.csv"]),
            "requisition": len(rows["requisitions.csv"]),
            "quote": len(rows["quotes.csv"]),
            "purchase_order": len(rows["purchase_orders.csv"]),
            "delivery": len(rows["deliveries.csv"]),
        },
        "anomalies": anomalies,
    }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return dataset_dir, manifest_path


def _write_catalog(tmp_path: Path, *, minimum_samples: int = 2) -> Path:
    payload = {
        "version": 1,
        "catalog_version": "1.0.0",
        "thresholds": [
            {
                "use_case": use_case,
                "multiplier": "2.5",
                "minimum_samples": minimum_samples,
                "fallback": "category_then_insufficient",
            }
            for use_case in ("price_deviation", "lead_time", "response_time")
        ],
    }
    path = tmp_path / f"thresholds-{minimum_samples}.yaml"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _write_gate(tmp_path: Path, use_cases: list[str], name: str = "gate.json") -> Path:
    path = tmp_path / name
    path.write_text(
        json.dumps(
            {
                "approval_reference": "owner-decision-test-d04",
                "approval_date": "2026-12-17",
                "approved_use_cases": use_cases,
            }
        ),
        encoding="utf-8",
    )
    return path


def _write_params(tmp_path: Path) -> Path:
    path = tmp_path / "params.yaml"
    path.write_text(_SHIPPED_PARAMS_TEXT, encoding="utf-8")
    return path


_SHIPPED_PARAMS_TEXT = 'isolation_forest:\n  n_estimators: 100\n  contamination: "auto"\n'


class RecordingModel:
    """Label-free fake candidate model capturing fit/predict protocol inputs."""

    def __init__(
        self,
        positive_ids: set[str] | None = None,
        *,
        prediction_length: int | None = None,
    ) -> None:
        self.positive_ids = _POSITIVE_IDS if positive_ids is None else set(positive_ids)
        self.prediction_length = prediction_length
        self.fit_calls: list[tuple[tuple[FeatureRow, ...], ModelHyperparameters, int]] = []
        self.predict_calls: list[tuple[FeatureRow, ...]] = []

    def fit(
        self,
        rows: Sequence[FeatureRow],
        hyperparameters: ModelHyperparameters,
        seed: int,
    ) -> None:
        self.fit_calls.append((tuple(rows), hyperparameters, seed))

    def predict(self, rows: Sequence[FeatureRow]) -> tuple[bool, ...]:
        self.predict_calls.append(tuple(rows))
        if self.prediction_length is not None:
            return tuple(False for _ in range(self.prediction_length))
        return tuple(row.entity_id in self.positive_ids for row in rows)


class _Inputs:
    def __init__(self, tmp_path: Path, *, minimum_samples: int = 2) -> None:
        dataset_dir, manifest_path = _write_protocol_dataset(tmp_path)
        catalog_path = _write_catalog(tmp_path, minimum_samples=minimum_samples)
        self.dataset_dir = dataset_dir
        self.manifest_path = manifest_path
        self.catalog_path = catalog_path
        self.config: EvaluationConfig = load_evaluation_config(SHIPPED_CONFIG)
        self.catalog = load_anomaly_threshold_catalog(catalog_path)
        self.dataset = load_synthetic_dataset(dataset_dir, manifest_path)
        self.hyperparameters = load_model_hyperparameters(SHIPPED_PARAMS)


def _evaluate_fixture(inputs: _Inputs, model: RecordingModel) -> EvaluationRun:
    return evaluate(
        config=inputs.config,
        gate_use_cases=(UseCase.LEAD_TIME,),
        gate_recorded=True,
        approval_reference="owner-decision-test-d04",
        approval_date=date(2026, 12, 17),
        dataset=inputs.dataset,
        catalog=inputs.catalog,
        model=model,
        hyperparameters=inputs.hyperparameters,
    )


def _load_cli() -> ModuleType:
    spec = importlib.util.spec_from_file_location("evaluate_anomalies_cli", CLI_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Rolling protocol, leakage prevention, and result envelope
# ---------------------------------------------------------------------------


def test_evaluation_clears_threshold_with_complete_result_envelope(
    tmp_path: Path,
) -> None:
    inputs = _Inputs(tmp_path)
    model = RecordingModel()

    assert isinstance(model, CandidateModel)
    run = _evaluate_fixture(inputs, model)

    assert len(run.results) == 1
    result = run.results[0]
    assert result.use_case is UseCase.LEAD_TIME
    assert result.approval_status == "APPROVED"
    assert result.outcome is Outcome.CLEARS_THRESHOLD
    assert result.evaluated_period_start == date(2026, 1, 1)
    assert result.evaluated_period_end == date(2026, 1, 1)
    assert result.evaluated_month_count == 1
    assert result.matched_count == 3
    assert result.exclusions.insufficient_data == 0
    assert result.exclusions.ineligible == 0
    assert result.reason is None

    assert result.baseline.counts.true_positive == 1
    assert result.baseline.counts.false_positive == 0
    assert result.baseline.counts.false_negative == 1
    assert result.baseline.counts.true_negative == 1
    assert result.baseline.metrics.precision == Decimal(1)
    assert result.baseline.metrics.recall == Decimal("0.5")
    assert result.baseline.metrics.f1 == Decimal(2) / Decimal(3)

    assert result.candidate.counts.true_positive == 2
    assert result.candidate.counts.false_positive == 0
    assert result.candidate.counts.false_negative == 0
    assert result.candidate.counts.true_negative == 1
    assert result.candidate.metrics.precision == Decimal(1)
    assert result.candidate.metrics.recall == Decimal(1)
    assert result.candidate.metrics.f1 == Decimal(1)

    assert result.threshold_check.precision_at_least_baseline is True
    assert result.threshold_check.recall_at_least_baseline is True
    assert result.threshold_check.f1_uplift_at_least_5pp is True
    assert result.threshold_check.passed is True

    provenance = result.provenance
    assert provenance.dataset_id == "synthetic-protocol-001"
    assert provenance.manifest_parameters_hash == "b" * 64
    assert provenance.evaluation_version == "1.0.0"
    assert provenance.feature_contract_version == "1.0.0"
    assert provenance.seed == 20261217
    assert provenance.model_name == "isolation_forest"
    assert provenance.hyperparameters == ModelHyperparameters(
        n_estimators=100, contamination="auto"
    )
    assert provenance.baseline_detection_version == inputs.catalog.detection_version
    assert run.provenance == provenance


def test_fit_rows_exclude_detection_month_and_labels(tmp_path: Path) -> None:
    inputs = _Inputs(tmp_path)
    model = RecordingModel()

    _evaluate_fixture(inputs, model)

    assert len(model.fit_calls) == 1
    fit_rows, hyperparameters, seed = model.fit_calls[0]
    assert seed == 20261217
    assert hyperparameters == inputs.hyperparameters
    fit_ids = {row.entity_id for row in fit_rows}
    assert fit_ids == set(_HISTORY_IDS)
    assert fit_ids.isdisjoint(_DETECTION_IDS)
    assert len(fit_rows) == 24
    for row in fit_rows:
        assert len(row.values) == 9
        assert not hasattr(row, "label")

    assert len(model.predict_calls) == 1
    predict_rows = model.predict_calls[0]
    assert {row.entity_id for row in predict_rows} == set(_DETECTION_IDS)


def test_candidate_missing_anomalies_does_not_clear_with_undefined_metrics(
    tmp_path: Path,
) -> None:
    inputs = _Inputs(tmp_path)
    model = RecordingModel(set())

    run = _evaluate_fixture(inputs, model)

    result = run.results[0]
    assert result.outcome is Outcome.DOES_NOT_CLEAR_THRESHOLD
    assert result.reason is None
    assert result.candidate.counts.true_positive == 0
    assert result.candidate.counts.false_negative == 2
    assert result.candidate.counts.true_negative == 1
    assert result.candidate.metrics.precision is None
    assert result.candidate.metrics.recall == Decimal(0)
    assert result.candidate.metrics.f1 == Decimal(0)
    assert result.threshold_check.f1_uplift == Decimal(0) - Decimal(2) / Decimal(3)
    assert result.threshold_check.passed is False
    report = render_report(run)
    assert "precision=undefined, recall=0.0000, F1=0.0000" in report


def test_preflight_and_evaluate_mark_insufficient_baseline_as_not_evaluated(
    tmp_path: Path,
) -> None:
    inputs = _Inputs(tmp_path, minimum_samples=100)
    model = RecordingModel()

    preflights = preflight_evaluability(
        gate_use_cases=(UseCase.LEAD_TIME,),
        dataset=inputs.dataset,
        catalog=inputs.catalog,
    )
    assert len(preflights) == 1
    preflight = preflights[0]
    assert preflight.use_case is UseCase.LEAD_TIME
    assert preflight.evaluable is False
    assert preflight.detection_months == (date(2026, 1, 1),)
    assert preflight.matched_count == 0
    assert preflight.insufficient_data_count == 3
    assert preflight.reason is not None

    run = evaluate(
        config=inputs.config,
        gate_use_cases=(UseCase.LEAD_TIME,),
        gate_recorded=True,
        approval_reference="owner-decision-test-d04",
        approval_date=date(2026, 12, 17),
        dataset=inputs.dataset,
        catalog=inputs.catalog,
        model=model,
        hyperparameters=None,
    )

    assert model.fit_calls == []
    assert model.predict_calls == []
    result = run.results[0]
    assert result.outcome is Outcome.NOT_EVALUATED
    assert result.matched_count == 0
    assert result.evaluated_month_count == 1
    assert result.evaluated_period_start == date(2026, 1, 1)
    assert result.evaluated_period_end == date(2026, 1, 1)
    assert result.exclusions.insufficient_data == 3
    assert result.exclusions.ineligible == 0
    assert result.reason is not None
    assert run.provenance.hyperparameters is None


def test_gate_closure_runs_no_training_or_scoring(tmp_path: Path) -> None:
    inputs = _Inputs(tmp_path)
    model = RecordingModel()

    run = evaluate(
        config=inputs.config,
        gate_use_cases=(),
        gate_recorded=False,
        approval_reference=None,
        approval_date=None,
        dataset=inputs.dataset,
        catalog=inputs.catalog,
        model=model,
        hyperparameters=inputs.hyperparameters,
    )

    assert run.results == ()
    assert run.gate.recorded is False
    assert run.gate.approved_use_cases == ()
    assert run.provenance.hyperparameters is None
    assert model.fit_calls == []
    assert model.predict_calls == []

    report = render_report(run)
    assert "D-04 record present:** no" in report
    assert "**Approval reference:** not recorded" in report
    assert "**Approved use cases:** none" in report
    assert "Deterministic-only closure" in report
    assert "No use case is approved" in report
    assert "not loaded (no candidate training/scoring)" in report
    assert "### `" not in report


def test_closure_with_empty_recorded_gate_reports_recorded_but_unapproved(
    tmp_path: Path,
) -> None:
    inputs = _Inputs(tmp_path)
    model = RecordingModel()

    run = evaluate(
        config=inputs.config,
        gate_use_cases=(),
        gate_recorded=True,
        approval_reference="owner-decision-test-d04",
        approval_date=date(2026, 12, 17),
        dataset=inputs.dataset,
        catalog=inputs.catalog,
        model=model,
    )

    assert run.results == ()
    assert run.gate.recorded is True
    assert run.gate.approved_use_cases == ()
    assert model.fit_calls == []
    report = render_report(run)
    assert "D-04 record present:** yes" in report
    assert "Approved use cases:** none" in report


def test_evaluable_run_requires_model_and_hyperparameters(tmp_path: Path) -> None:
    inputs = _Inputs(tmp_path)
    model = RecordingModel()

    with pytest.raises(EvaluationProtocolError) as excinfo:
        evaluate(
            config=inputs.config,
            gate_use_cases=(UseCase.LEAD_TIME,),
            gate_recorded=True,
            approval_reference="ref",
            approval_date=date(2026, 12, 17),
            dataset=inputs.dataset,
            catalog=inputs.catalog,
            model=model,
            hyperparameters=None,
        )
    assert excinfo.value.code == "EVALUATION_PROTOCOL_PARAMS_MISSING"

    with pytest.raises(EvaluationProtocolError) as excinfo:
        evaluate(
            config=inputs.config,
            gate_use_cases=(UseCase.LEAD_TIME,),
            gate_recorded=True,
            approval_reference="ref",
            approval_date=date(2026, 12, 17),
            dataset=inputs.dataset,
            catalog=inputs.catalog,
            model=None,
            hyperparameters=inputs.hyperparameters,
        )
    assert excinfo.value.code == "EVALUATION_PROTOCOL_MODEL_MISSING"


def test_misaligned_model_prediction_length_fails_closed(tmp_path: Path) -> None:
    inputs = _Inputs(tmp_path)
    model = RecordingModel(prediction_length=1)

    with pytest.raises(EvaluationProtocolError) as excinfo:
        _evaluate_fixture(inputs, model)

    assert excinfo.value.code == "EVALUATION_PROTOCOL_PREDICTION_MISMATCH"


def test_baseline_adapter_delegates_to_authoritative_engine(tmp_path: Path) -> None:
    inputs = _Inputs(tmp_path)
    month = date(2026, 1, 1)
    extracted = inputs.dataset.extract(month)
    observations = tuple(item.observation for item in extracted.lead_time)

    adapted = classify_month(
        use_case=UseCase.LEAD_TIME,
        detection_month=month,
        observations=observations,
        catalog=inputs.catalog,
    )
    engine_results = classify(
        UseCase.LEAD_TIME,
        month,
        observations,
        inputs.catalog,
    )

    assert adapted == engine_results
    by_entity = {result.entity_id: result for result in adapted}
    assert is_matched_classification(by_entity["d-025"]) is True
    assert by_entity["d-025"].classification.value == "ANOMALY"
    assert by_entity["d-026"].classification.value == "NORMAL"
    assert by_entity["d-027"].classification.value == "NORMAL"


def test_feature_rows_use_history_only_and_skip_unmeasurable_targets() -> None:
    history = [
        LeadTimeObservation(
            entity_id="h-1",
            supplier_id="SUP-1",
            category="CAT-A",
            committed_date=date(2025, 1, 10),
            delivered_on=date(2025, 1, 11),
        ),
        LeadTimeObservation(
            entity_id="h-2",
            supplier_id="SUP-1",
            category="CAT-A",
            committed_date=date(2025, 2, 10),
            delivered_on=date(2025, 2, 13),
        ),
    ]
    target = [
        LeadTimeObservation(
            entity_id="t-1",
            supplier_id="SUP-1",
            category="CAT-A",
            committed_date=date(2025, 3, 1),
            delivered_on=date(2025, 3, 11),
        )
    ]

    rows = build_feature_rows(UseCase.LEAD_TIME, history, target)

    assert len(rows) == 1
    row = rows[0]
    assert row.entity_id == "t-1"
    assert len(row.values) == 9
    assert row.values[0] == 10.0
    assert row.values[1] == 2.0
    assert row.values[5] > 0
    assert row.values[8] == 2.0


# ---------------------------------------------------------------------------
# Determinism and report content
# ---------------------------------------------------------------------------


def test_identical_inputs_produce_identical_results_and_report(tmp_path: Path) -> None:
    inputs = _Inputs(tmp_path)
    first = _evaluate_fixture(inputs, RecordingModel())
    second = _evaluate_fixture(inputs, RecordingModel())

    assert first == second
    first_report = render_report(first)
    second_report = render_report(second)
    assert first_report == second_report
    assert first_report.encode("utf-8") == second_report.encode("utf-8")


def test_report_contains_required_fields_and_limitations(tmp_path: Path) -> None:
    inputs = _Inputs(tmp_path)

    report = render_report(_evaluate_fixture(inputs, RecordingModel()))

    expected_fragments = [
        "# 004 — ML Candidate Evaluation Report",
        "D-04 record present:** yes",
        "owner-decision-test-d04",
        "2026-12-17",
        "`lead_time`",
        "synthetic-protocol-001",
        "b" * 64,
        "Evaluation version | `1.0.0`",
        "Feature contract version | `1.0.0`",
        "Random seed | `20261217`",
        "`isolation_forest.n_estimators=100`",
        "`isolation_forest.contamination=auto`",
        "### `lead_time`",
        "Gate status:** APPROVED",
        "Outcome:** `CLEARS_THRESHOLD`",
        "Evaluated periods:** 2026-01-01 to 2026-01-01 (1 months)",
        "Matched set:** 3",
        "Exclusions:** `INSUFFICIENT_DATA` = 0; ineligible/unmeasurable/unlinked = 0",
        "Threshold comparison:** precision ≥ baseline: pass; recall ≥ baseline: pass;",
        "F1 uplift ≥ 0.05 (5 pp): pass (uplift: 0.3333)",
        "Baseline (deterministic):** TP=1, FP=0, FN=1, TN=1; "
        "precision=1.0000, recall=0.5000, F1=0.6667",
        "Candidate (`isolation_forest`):** TP=2, FP=0, FN=0, TN=1; "
        "precision=1.0000, recall=1.0000, F1=1.0000",
        "Synthetic-data limitation",
        "No operational integration",
        "synthetic",
        "does not authorize integration",
        "Limitations and residual risks",
        "MLflow/DVC tooling",
    ]
    for fragment in expected_fragments:
        assert fragment in report


# ---------------------------------------------------------------------------
# Offline CLI entrypoint
# ---------------------------------------------------------------------------


def test_cli_closure_renders_report_without_sklearn_or_params(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli = _load_cli()
    dataset_dir, manifest_path = _write_protocol_dataset(tmp_path)
    catalog_path = _write_catalog(tmp_path)
    gate_path = _write_gate(tmp_path, [], "closure-gate.json")
    output_dir = tmp_path / "out"
    output_dir.mkdir()
    report_path = output_dir / "closure_report.md"
    monkeypatch.setitem(sys.modules, "sklearn", None)

    exit_code = cli.main(
        [
            "--dataset-dir",
            str(dataset_dir),
            "--manifest",
            str(manifest_path),
            "--config",
            str(SHIPPED_CONFIG),
            "--gate",
            str(gate_path),
            "--catalog",
            str(catalog_path),
            "--params",
            str(tmp_path / "absent-params.yaml"),
            "--report",
            str(report_path),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.out == ""
    assert report_path.is_file()
    content = report_path.read_text(encoding="utf-8")
    assert "Deterministic-only closure" in content
    assert "Approved use cases:** none" in content
    assert "No use case is approved" in content
    assert list(output_dir.iterdir()) == [report_path]


def test_cli_runs_fixture_evaluation_with_injected_model(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli = _load_cli()
    dataset_dir, manifest_path = _write_protocol_dataset(tmp_path)
    catalog_path = _write_catalog(tmp_path)
    gate_path = _write_gate(tmp_path, ["lead_time"])
    params_path = _write_params(tmp_path)
    model = RecordingModel()
    monkeypatch.setattr(cli, "IsolationForestModel", lambda: model)

    exit_code = cli.main(
        [
            "--dataset-dir",
            str(dataset_dir),
            "--manifest",
            str(manifest_path),
            "--config",
            str(SHIPPED_CONFIG),
            "--gate",
            str(gate_path),
            "--catalog",
            str(catalog_path),
            "--params",
            str(params_path),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 0
    assert captured.err == ""
    assert "Outcome:** `CLEARS_THRESHOLD`" in captured.out
    assert len(model.fit_calls) == 1
    assert model.predict_calls

    report_path = tmp_path / "reported.md"
    second_model = RecordingModel()
    monkeypatch.setattr(cli, "IsolationForestModel", lambda: second_model)
    second_exit = cli.main(
        [
            "--dataset-dir",
            str(dataset_dir),
            "--manifest",
            str(manifest_path),
            "--config",
            str(SHIPPED_CONFIG),
            "--gate",
            str(gate_path),
            "--catalog",
            str(catalog_path),
            "--params",
            str(params_path),
            "--report",
            str(report_path),
        ]
    )
    second_captured = capsys.readouterr()
    assert second_exit == 0
    assert second_captured.out == ""
    assert report_path.read_text(encoding="utf-8").rstrip("\n") == captured.out.rstrip("\n")


def test_cli_failures_are_nonzero_and_sanitized(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli = _load_cli()

    exit_code = cli.main(
        [
            "--dataset-dir",
            str(tmp_path / "absent-dataset"),
            "--manifest",
            str(tmp_path / "absent-manifest.json"),
            "--config",
            str(tmp_path / "absent-config.yaml"),
            "--gate",
            str(tmp_path / "absent-gate.json"),
            "--catalog",
            str(tmp_path / "absent-catalog.yaml"),
            "--params",
            str(tmp_path / "absent-params.yaml"),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 2
    assert captured.out == ""
    assert "EVALUATION_CONFIG_MISSING" in captured.err
    assert "Traceback" not in captured.err
    assert "absent-config" not in captured.err


def test_cli_report_write_failure_is_sanitized(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    cli = _load_cli()
    dataset_dir, manifest_path = _write_protocol_dataset(tmp_path)
    catalog_path = _write_catalog(tmp_path)
    gate_path = _write_gate(tmp_path, [], "closure-gate.json")
    blocker = tmp_path / "blocker"
    blocker.write_text("file", encoding="utf-8")

    exit_code = cli.main(
        [
            "--dataset-dir",
            str(dataset_dir),
            "--manifest",
            str(manifest_path),
            "--config",
            str(SHIPPED_CONFIG),
            "--gate",
            str(gate_path),
            "--catalog",
            str(catalog_path),
            "--params",
            str(tmp_path / "absent-params.yaml"),
            "--report",
            str(blocker / "report.md"),
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "EVALUATION_REPORT_WRITE_FAILED" in captured.err
    assert "Traceback" not in captured.err


# ---------------------------------------------------------------------------
# Candidate model adapters
# ---------------------------------------------------------------------------


def test_isolation_forest_adapter_requires_fitted_state_and_rows() -> None:
    adapter = IsolationForestModel()
    rows = [FeatureRow(entity_id="e-1", values=(1.0, 2.0))]
    hyperparameters = ModelHyperparameters(n_estimators=10, contamination="auto")

    with pytest.raises(EvaluationModelError) as excinfo:
        adapter.predict(rows)
    assert excinfo.value.code == "EVALUATION_MODEL_NOT_FITTED"

    with pytest.raises(EvaluationModelError) as excinfo:
        adapter.fit([], hyperparameters, 7)
    assert excinfo.value.code == "EVALUATION_MODEL_NO_TRAINING_ROWS"


def test_isolation_forest_adapter_reports_missing_optional_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = IsolationForestModel()
    rows = [FeatureRow(entity_id="e-1", values=(1.0, 2.0))]
    hyperparameters = ModelHyperparameters(n_estimators=10, contamination="auto")
    monkeypatch.setitem(sys.modules, "sklearn", None)

    with pytest.raises(EvaluationModelError) as excinfo:
        adapter.fit(rows, hyperparameters, 7)

    assert excinfo.value.code == "EVALUATION_MODEL_DEPENDENCY_MISSING"


def test_isolation_forest_adapter_is_deterministic_when_ml_extra_available() -> None:
    pytest.importorskip("sklearn.ensemble")
    rows = [
        FeatureRow(entity_id=f"e-{index}", values=(float(index), float(index % 3), 1.0))
        for index in range(1, 13)
    ]
    hyperparameters = ModelHyperparameters(n_estimators=10, contamination="0.2")

    first = IsolationForestModel()
    first.fit(rows, hyperparameters, 11)
    first_predictions = first.predict(rows)

    second = IsolationForestModel()
    second.fit(rows, hyperparameters, 11)
    second_predictions = second.predict(rows)

    assert len(first_predictions) == len(rows)
    assert all(isinstance(value, bool) for value in first_predictions)
    assert first_predictions == second_predictions
    assert first.predict([]) == ()


# ---------------------------------------------------------------------------
# Static boundary and no-side-effect checks
# ---------------------------------------------------------------------------


def test_runtime_sources_do_not_import_evaluation_package() -> None:
    offenders: list[Path] = []
    for path in (REPO_ROOT / "src" / "app").rglob("*.py"):
        if EVALUATION_PACKAGE in path.parents or REPRODUCIBILITY_PACKAGE in path.parents:
            continue
        if "anomaly_evaluation" in path.read_text(encoding="utf-8"):
            offenders.append(path)
    assert offenders == []


def test_evaluation_sources_have_no_top_level_runtime_or_tracking_imports() -> None:
    forbidden = {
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
        "mlflow",
        "dvc",
        "pandas",
        "numpy",
        "sklearn",
        "torch",
        "transformers",
        "xgboost",
    }
    modules = list(EVALUATION_PACKAGE.glob("*.py")) + [CLI_PATH]
    for path in modules:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        top_level_imports: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                top_level_imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                top_level_imports.add(node.module.split(".")[0])
        assert top_level_imports.isdisjoint(forbidden), path
        for inner in ast.walk(tree):
            if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute):
                assert inner.func.attr not in {"now", "today", "utcnow"}, path


def test_dependencies_keep_ml_packages_optional() -> None:
    payload = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    runtime = [dep.lower() for dep in payload["project"]["dependencies"]]
    ml_extra = [dep.lower() for dep in payload["project"]["optional-dependencies"]["ml"]]

    for forbidden in ("scikit-learn", "mlflow", "dvc"):
        assert not any(dep.startswith(forbidden) for dep in runtime)
    assert any(dep.startswith("scikit-learn") for dep in ml_extra)
    assert any(dep.startswith("mlflow") for dep in ml_extra)
    assert not any(dep.startswith("dvc") for dep in ml_extra)


def test_evaluation_has_no_file_or_directory_side_effects(tmp_path: Path) -> None:
    inputs = _Inputs(tmp_path)

    def snapshot() -> dict[str, bytes]:
        return {
            str(path.relative_to(tmp_path)): path.read_bytes()
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        }

    before = snapshot()
    run = _evaluate_fixture(inputs, RecordingModel())
    render_report(run)
    after = snapshot()

    assert before == after


def test_gate_loader_used_by_protocol_reads_recorded_approval(tmp_path: Path) -> None:
    gate_path = _write_gate(tmp_path, ["lead_time", "response_time"])
    gate = load_d04_gate(gate_path)

    assert gate.recorded is True
    assert gate.approved_use_cases == (UseCase.LEAD_TIME, UseCase.RESPONSE_TIME)
    assert gate.approval_date == date(2026, 12, 17)
    assert gate.approval_reference == "owner-decision-test-d04"


def test_config_loader_error_type_is_shared() -> None:
    with pytest.raises(EvaluationConfigError):
        load_evaluation_config(REPO_ROOT / "config" / "absent.yaml")
