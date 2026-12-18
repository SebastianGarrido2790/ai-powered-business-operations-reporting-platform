"""Canonical hyperparameter and optional dependency scope tests (SDD 005).

Governed by:
- SDD 005 FR-RP-04, FR-RP-05, FR-RP-15; AC-02, AC-10, AC-11; plan 1.3, 1.6.
- M4-D05.1 and M4-D06: ``params.yaml`` is the single canonical hyperparameter
  source; MLflow is confined to the optional dev/ML dependency scope.
- INV-003/INV-014/INV-017: no runtime coupling; provenance is explicit.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
import yaml  # type: ignore[import-untyped]

from app.modules.sourcing.anomaly_evaluation import (
    EvaluationConfigError,
    ModelHyperparameters,
    load_evaluation_config,
    load_model_hyperparameters,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIPPED_PARAMS = REPO_ROOT / "params.yaml"
SHIPPED_CONFIG = REPO_ROOT / "config" / "anomaly_evaluation.yaml"
PYPROJECT = REPO_ROOT / "pyproject.toml"
UV_LOCK = REPO_ROOT / "uv.lock"


def _write_text(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def _write_yaml(tmp_path: Path, name: str, payload: object) -> Path:
    return _write_text(tmp_path, name, yaml.safe_dump(payload, sort_keys=False))


def _params_payload(
    *,
    n_estimators: object = 100,
    contamination: object = "auto",
) -> dict[str, object]:
    return {
        "isolation_forest": {
            "n_estimators": n_estimators,
            "contamination": contamination,
        }
    }


def test_shipped_params_contain_only_canonical_isolation_forest_values() -> None:
    raw = yaml.safe_load(SHIPPED_PARAMS.read_text(encoding="utf-8"))

    assert set(raw) == {"isolation_forest"}
    isolation_forest = raw["isolation_forest"]
    assert set(isolation_forest) == {"n_estimators", "contamination"}
    assert isolation_forest["n_estimators"] == 100
    assert type(isolation_forest["n_estimators"]) is int
    assert isolation_forest["contamination"] == "auto"
    assert type(isolation_forest["contamination"]) is str


def test_shipped_params_load_read_only_through_004_contract() -> None:
    before = SHIPPED_PARAMS.read_bytes()

    loaded = load_model_hyperparameters(SHIPPED_PARAMS)

    assert loaded == ModelHyperparameters(n_estimators=100, contamination="auto")
    assert SHIPPED_PARAMS.read_bytes() == before


def test_shipped_evaluation_config_does_not_duplicate_hyperparameters() -> None:
    raw = yaml.safe_load(SHIPPED_CONFIG.read_text(encoding="utf-8"))

    assert set(raw) == {"version", "evaluation_version", "feature_contract_version", "seed"}
    assert "n_estimators" not in raw
    assert "contamination" not in raw
    assert "isolation_forest" not in raw
    loaded = load_evaluation_config(SHIPPED_CONFIG)
    assert loaded.evaluation_version == "1.0.0"
    assert loaded.feature_contract_version == "1.0.0"


@pytest.mark.parametrize("field", ["n_estimators", "contamination", "isolation_forest"])
def test_evaluation_config_rejects_duplicate_hyperparameter_source(
    tmp_path: Path, field: str
) -> None:
    payload = yaml.safe_load(SHIPPED_CONFIG.read_text(encoding="utf-8"))
    payload[field] = 100
    path = _write_yaml(tmp_path, "evaluation.yaml", payload)

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_evaluation_config(path)

    assert excinfo.value.code == "EVALUATION_CONFIG_INVALID"


def test_missing_params_file_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(tmp_path / "absent-params.yaml")

    assert excinfo.value.code == "EVALUATION_PARAMS_MISSING"


def test_duplicate_params_key_fails_closed(tmp_path: Path) -> None:
    path = _write_text(
        tmp_path,
        "params.yaml",
        "isolation_forest:\n  n_estimators: 100\n  n_estimators: 200\n  contamination: auto\n",
    )

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_MALFORMED"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"isolation_forest": {"n_estimators": 100, "contamination": "auto"}, "extra": 1},
        {"other_model": {"n_estimators": 100, "contamination": "auto"}},
        {"isolation_forest": None},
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
def test_params_missing_unknown_or_incomplete_keys_fail_closed(
    tmp_path: Path, payload: object
) -> None:
    path = _write_yaml(tmp_path, "params.yaml", payload)

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_INVALID"


@pytest.mark.parametrize(
    "n_estimators",
    [0, -1, True, False, 100.0, "100", None, [100]],
)
def test_invalid_n_estimators_fails_closed(tmp_path: Path, n_estimators: object) -> None:
    path = _write_yaml(tmp_path, "params.yaml", _params_payload(n_estimators=n_estimators))

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_INVALID"


@pytest.mark.parametrize(
    "contamination",
    ["0", "0.0", "0.51", "-0.1", "abc", "", True, None, float("nan"), float("inf")],
)
def test_invalid_contamination_fails_closed(tmp_path: Path, contamination: object) -> None:
    path = _write_yaml(tmp_path, "params.yaml", _params_payload(contamination=contamination))

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_INVALID"


def test_params_diagnostics_do_not_echo_raw_values(tmp_path: Path) -> None:
    marker = "SECRET_PARAM_VALUE_9173"
    path = _write_yaml(tmp_path, "params.yaml", _params_payload(contamination=marker))

    with pytest.raises(EvaluationConfigError) as excinfo:
        load_model_hyperparameters(path)

    assert excinfo.value.code == "EVALUATION_PARAMS_INVALID"
    assert marker not in excinfo.value.message
    assert marker not in str(excinfo.value)


def test_mlflow_is_confined_to_optional_ml_extra() -> None:
    payload = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    project = payload["project"]
    runtime = [dependency.lower() for dependency in project["dependencies"]]
    extras = {
        name: [dependency.lower() for dependency in dependencies]
        for name, dependencies in project["optional-dependencies"].items()
    }

    assert not any(
        dependency.startswith(("mlflow", "dvc", "scikit-learn")) for dependency in runtime
    )
    assert any(dependency.startswith("mlflow") for dependency in extras["ml"])
    assert any(dependency.startswith("scikit-learn") for dependency in extras["ml"])
    assert "mlflow" not in extras["dev"]
    assert "mlflow" not in extras["llm"]
    assert "mlflow" not in extras["observability"]
    assert all(
        "dvc" not in dependency for dependencies in extras.values() for dependency in dependencies
    )


def test_lockfile_contains_mlflow_and_no_dvc_package() -> None:
    lock = tomllib.loads(UV_LOCK.read_text(encoding="utf-8"))
    package_names = {package["name"].lower() for package in lock["package"]}

    assert "mlflow" in package_names
    assert "dvc" not in package_names
