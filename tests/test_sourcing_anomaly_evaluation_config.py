"""Evaluation configuration, canonical params, and D-04 gate loader tests (SDD 004).

Governed by:
- SDD 004 FR-ML-01, FR-ML-02, FR-ML-04, FR-ML-06, FR-ML-16, FR-ML-18; AC-01, AC-08.
- M4-D04 recorded human gate; M4-D05.1/D-06 canonical ``params.yaml`` boundary.
- INV-010: malformed, missing, or unknown inputs fail closed without defaults.
- INV-016: sanitized diagnostics never dump raw values or secrets.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]

from app.modules.sourcing.anomaly_evaluation.config import (
    EvaluationConfigError,
    EvaluationGateError,
    load_d04_gate,
    load_evaluation_config,
    load_model_hyperparameters,
)
from app.modules.sourcing.anomaly_evaluation.types import ModelHyperparameters
from app.modules.sourcing.config.anomaly_thresholds import UseCase

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIPPED_CONFIG = REPO_ROOT / "config" / "anomaly_evaluation.yaml"
SHIPPED_PARAMS = REPO_ROOT / "params.yaml"
SHIPPED_GATE = (
    REPO_ROOT / "reports" / "docs" / "phases" / "m4" / "004-ml-evaluation" / "d04_approval.json"
)


def _config_payload() -> dict[str, Any]:
    return {
        "version": 1,
        "evaluation_version": "1.0.0",
        "feature_contract_version": "1.0.0",
        "seed": 20261217,
    }


def _params_payload(**overrides: object) -> dict[str, Any]:
    nested: dict[str, object] = {"n_estimators": 100, "contamination": "auto"}
    nested.update(overrides)
    return {"isolation_forest": nested}


def _write_yaml(tmp_path: Path, payload: object, name: str = "config.yaml") -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _write_raw(tmp_path: Path, text: str, name: str = "config.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _gate_payload(**overrides: object) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "approval_reference": "owner-decision-test",
        "approval_date": "2026-12-17",
        "approved_use_cases": ["price_deviation", "lead_time", "response_time"],
    }
    payload.update(overrides)
    return payload


def _write_gate(tmp_path: Path, payload: object, name: str = "gate.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Evaluation configuration
# ---------------------------------------------------------------------------


def test_shipped_configuration_loads_with_declared_versions_and_seed() -> None:
    config = load_evaluation_config(SHIPPED_CONFIG)

    assert config.version == 1
    assert config.evaluation_version == "1.0.0"
    assert config.feature_contract_version == "1.0.0"
    assert config.seed == 20261217


def test_valid_custom_configuration_loads(tmp_path: Path) -> None:
    payload = _config_payload()
    payload["evaluation_version"] = "2.3.4"
    payload["feature_contract_version"] = "0.9.0"
    payload["seed"] = 0

    config = load_evaluation_config(_write_yaml(tmp_path, payload))

    assert config.evaluation_version == "2.3.4"
    assert config.feature_contract_version == "0.9.0"
    assert config.seed == 0


def test_missing_configuration_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(EvaluationConfigError) as excinfo:
        load_evaluation_config(tmp_path / "absent.yaml")

    assert excinfo.value.code == "EVALUATION_CONFIG_MISSING"


def test_malformed_configuration_yaml_fails_closed(tmp_path: Path) -> None:
    path = _write_raw(tmp_path, "version: 1\nevaluation_version: [\n")

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_evaluation_config(path)

    assert excinfo.value.code == "EVALUATION_CONFIG_MALFORMED"


def test_duplicate_configuration_keys_fail_closed(tmp_path: Path) -> None:
    path = _write_raw(
        tmp_path,
        "version: 1\nversion: 1\nevaluation_version: '1.0.0'\n"
        "feature_contract_version: '1.0.0'\nseed: 1\n",
    )

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_evaluation_config(path)

    assert excinfo.value.code == "EVALUATION_CONFIG_MALFORMED"


@pytest.mark.parametrize("payload", [[], "not-a-map", 42, None])
def test_configuration_top_level_must_be_a_mapping(tmp_path: Path, payload: object) -> None:
    path = _write_yaml(tmp_path, payload)

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_evaluation_config(path)

    assert excinfo.value.code == "EVALUATION_CONFIG_INVALID"


@pytest.mark.parametrize(
    "mutation",
    [
        {"version": 2},
        {"version": "1"},
        {"version": True},
        {"evaluation_version": "1.0"},
        {"evaluation_version": "v1.0.0"},
        {"evaluation_version": "1.0.0.0"},
        {"evaluation_version": 1},
        {"evaluation_version": None},
        {"feature_contract_version": "1.0"},
        {"feature_contract_version": "1.0.0-beta"},
        {"feature_contract_version": None},
        {"seed": -1},
        {"seed": "20261217"},
        {"seed": 1.5},
        {"seed": True},
        {"seed": None},
        {"unexpected": True},
    ],
)
def test_invalid_configuration_fields_are_rejected(
    tmp_path: Path, mutation: dict[str, object]
) -> None:
    payload = _config_payload()
    payload.update(mutation)
    path = _write_yaml(tmp_path, payload)

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_evaluation_config(path)

    assert excinfo.value.code == "EVALUATION_CONFIG_INVALID"


@pytest.mark.parametrize(
    "missing",
    ["version", "evaluation_version", "feature_contract_version", "seed"],
)
def test_missing_configuration_fields_are_rejected(tmp_path: Path, missing: str) -> None:
    payload = _config_payload()
    del payload[missing]
    path = _write_yaml(tmp_path, payload)

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_evaluation_config(path)

    assert excinfo.value.code == "EVALUATION_CONFIG_INVALID"


def test_configuration_diagnostics_do_not_echo_raw_values(tmp_path: Path) -> None:
    marker = "SECRET_RAW_CONFIG_9371"
    payload = _config_payload()
    payload["evaluation_version"] = marker
    path = _write_yaml(tmp_path, payload)

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_evaluation_config(path)

    assert marker not in excinfo.value.message
    assert marker not in str(excinfo.value)


# ---------------------------------------------------------------------------
# Canonical params.yaml hyperparameters
# ---------------------------------------------------------------------------


def test_shipped_parameters_load_canonical_isolation_forest_values() -> None:
    hyperparameters = load_model_hyperparameters(SHIPPED_PARAMS)

    assert hyperparameters == ModelHyperparameters(n_estimators=100, contamination="auto")


@pytest.mark.parametrize(
    ("contamination", "expected"),
    [("auto", "auto"), ("0.25", "0.25"), ("0.50", "0.5"), (0.1, "0.1"), (0.5, "0.5")],
)
def test_valid_contamination_values_are_normalized(
    tmp_path: Path, contamination: object, expected: str
) -> None:
    path = _write_yaml(tmp_path, _params_payload(contamination=contamination), "params.yaml")

    hyperparameters = load_model_hyperparameters(path)

    assert hyperparameters.n_estimators == 100
    assert hyperparameters.contamination == expected


def test_missing_parameters_file_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(tmp_path / "absent.yaml")

    assert excinfo.value.code == "EVALUATION_PARAMS_MISSING"


def test_malformed_parameters_yaml_fails_closed(tmp_path: Path) -> None:
    path = _write_raw(tmp_path, "isolation_forest: [\n", "params.yaml")

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_MALFORMED"


@pytest.mark.parametrize("payload", [[], "not-a-map", 42, None])
def test_parameters_top_level_must_be_a_mapping(tmp_path: Path, payload: object) -> None:
    path = _write_yaml(tmp_path, payload, "params.yaml")

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_INVALID"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"isolation_forest": {"n_estimators": 100, "contamination": "auto"}, "extra": 1},
        {"other_model": {"n_estimators": 100, "contamination": "auto"}},
        {"isolation_forest": None},
        {"isolation_forest": []},
        {"isolation_forest": "auto"},
        {"isolation_forest": {"n_estimators": 100}},
        {"isolation_forest": {"contamination": "auto"}},
        {
            "isolation_forest": {
                "n_estimators": 100,
                "contamination": "auto",
                "max_samples": 10,
            }
        },
    ],
)
def test_parameters_structure_must_match_canonical_contract(
    tmp_path: Path, payload: object
) -> None:
    path = _write_yaml(tmp_path, payload, "params.yaml")

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_INVALID"


@pytest.mark.parametrize("n_estimators", [0, -1, True, 100.0, "100", None, [100]])
def test_n_estimators_must_be_a_positive_integer(tmp_path: Path, n_estimators: object) -> None:
    path = _write_yaml(tmp_path, _params_payload(n_estimators=n_estimators), "params.yaml")

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_INVALID"


@pytest.mark.parametrize(
    "contamination",
    ["0", "0.0", "0.51", "-0.1", "abc", "0.5.1", "", True, None, float("nan"), float("inf")],
)
def test_invalid_contamination_is_rejected(tmp_path: Path, contamination: object) -> None:
    path = _write_yaml(tmp_path, _params_payload(contamination=contamination), "params.yaml")

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_INVALID"


def test_parameters_diagnostics_do_not_echo_raw_values(tmp_path: Path) -> None:
    marker = "SECRET_CREDENTIAL_8371"
    path = _write_yaml(tmp_path, _params_payload(contamination=marker), "params.yaml")

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert marker not in excinfo.value.message
    assert marker not in str(excinfo.value)


# ---------------------------------------------------------------------------
# D-04 recorded human gate
# ---------------------------------------------------------------------------


def test_recorded_gate_approves_explicit_use_cases() -> None:
    gate = load_d04_gate(SHIPPED_GATE)

    assert gate.recorded is True
    assert gate.approval_reference == "owner-decision-2026-12-17-d04"
    assert gate.approval_date is not None
    assert gate.approval_date.isoformat() == "2026-12-17"
    assert gate.approved_use_cases == (
        UseCase.PRICE_DEVIATION,
        UseCase.LEAD_TIME,
        UseCase.RESPONSE_TIME,
    )


def test_absent_gate_record_approves_no_use_case(tmp_path: Path) -> None:
    gate = load_d04_gate(tmp_path / "absent.json")

    assert gate.recorded is False
    assert gate.approval_reference is None
    assert gate.approval_date is None
    assert gate.approved_use_cases == ()


def test_empty_approval_list_is_valid_and_approves_nothing(tmp_path: Path) -> None:
    path = _write_gate(tmp_path, _gate_payload(approved_use_cases=[]))

    gate = load_d04_gate(path)

    assert gate.recorded is True
    assert gate.approved_use_cases == ()


def test_approved_subset_is_preserved_in_declared_order(tmp_path: Path) -> None:
    path = _write_gate(tmp_path, _gate_payload(approved_use_cases=["response_time", "lead_time"]))

    gate = load_d04_gate(path)

    assert gate.approved_use_cases == (UseCase.RESPONSE_TIME, UseCase.LEAD_TIME)


def test_gate_path_that_is_not_a_regular_file_is_rejected(tmp_path: Path) -> None:
    directory = tmp_path / "gate-dir"
    directory.mkdir()

    with pytest.raises(EvaluationGateError) as excinfo:
        load_d04_gate(directory)

    assert excinfo.value.code == "EVALUATION_GATE_INVALID"


def test_malformed_gate_json_is_rejected(tmp_path: Path) -> None:
    path = _write_raw(tmp_path, "{not valid json", "gate.json")

    with pytest.raises(EvaluationGateError) as excinfo:
        load_d04_gate(path)

    assert excinfo.value.code == "EVALUATION_GATE_MALFORMED"


@pytest.mark.parametrize("payload", [[], "not-an-object", 42, None])
def test_gate_must_be_a_json_object(tmp_path: Path, payload: object) -> None:
    path = _write_gate(tmp_path, payload)

    with pytest.raises(EvaluationGateError) as excinfo:
        load_d04_gate(path)

    assert excinfo.value.code == "EVALUATION_GATE_INVALID"


@pytest.mark.parametrize(
    "mutation",
    [
        {"unexpected": True},
        {"approval_reference": ""},
        {"approval_reference": "   "},
        {"approval_reference": 12},
        {"approval_reference": None},
        {"approval_date": "not-a-date"},
        {"approval_date": "2026-13-01"},
        {"approval_date": 20261217},
        {"approval_date": None},
        {"approved_use_cases": "lead_time"},
        {"approved_use_cases": ["lead_time", 1]},
        {"approved_use_cases": ["invented_metric"]},
        {"approved_use_cases": ["lead_time", "lead_time"]},
    ],
)
def test_invalid_gate_fields_are_rejected(tmp_path: Path, mutation: dict[str, object]) -> None:
    path = _write_gate(tmp_path, _gate_payload(**mutation))

    with pytest.raises(EvaluationGateError) as excinfo:
        load_d04_gate(path)

    assert excinfo.value.code == "EVALUATION_GATE_INVALID"


@pytest.mark.parametrize("missing", ["approval_reference", "approval_date", "approved_use_cases"])
def test_missing_gate_fields_are_rejected(tmp_path: Path, missing: str) -> None:
    payload = _gate_payload()
    del payload[missing]
    path = _write_gate(tmp_path, payload)

    with pytest.raises(EvaluationGateError) as excinfo:
        load_d04_gate(path)

    assert excinfo.value.code == "EVALUATION_GATE_INVALID"
