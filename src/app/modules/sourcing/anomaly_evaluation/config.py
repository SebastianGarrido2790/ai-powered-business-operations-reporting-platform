"""Offline evaluation configuration, D-04 gate, and canonical parameter loaders.

Governed by:
- SDD 004 FR-ML-01, FR-ML-02, FR-ML-04, FR-ML-06, FR-ML-16, FR-ML-18.
- M4-D04 recorded human gate; M4-D05.1/D-06 canonical ``params.yaml`` boundary.
- INV-010: no silent defaults; invalid inputs fail closed.
- INV-016: sanitized diagnostics contain no raw configuration dumps or secrets.

``config/anomaly_evaluation.yaml`` holds non-hyperparameter settings only.
Isolation Forest hyperparameters are read read-only from ``params.yaml`` and
are validated atomically before any model fitting or scoring.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final, Literal

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ..config.anomaly_thresholds import UseCase
from .types import GateApproval, ModelHyperparameters

_VERSION_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d+\.\d+\.\d+$")
_DECIMAL_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d+(\.\d+)?$")
_GATE_KEYS: Final[frozenset[str]] = frozenset(
    {"approval_reference", "approval_date", "approved_use_cases"}
)
_PARAMS_TOP_KEYS: Final[frozenset[str]] = frozenset({"isolation_forest"})
_PARAMS_HYPERPARAMETER_KEYS: Final[frozenset[str]] = frozenset({"n_estimators", "contamination"})


class EvaluationError(Exception):
    """Sanitized fail-closed evaluation error."""

    def __init__(self, message: str, *, code: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class EvaluationConfigError(EvaluationError):
    """Invalid or unavailable evaluation configuration/parameters."""


class EvaluationGateError(EvaluationError):
    """Malformed D-04 gate record."""


class EvaluationDataError(EvaluationError):
    """Invalid or mismatched evaluation dataset/manifest."""


class EvaluationModelError(EvaluationError):
    """Candidate model dependency or fitting failure."""


class EvaluationProtocolError(EvaluationError):
    """Evaluation protocol or metric contract failure."""


@dataclass(frozen=True)
class EvaluationConfig:
    """Validated non-hyperparameter evaluation configuration."""

    version: int
    evaluation_version: str
    feature_contract_version: str
    seed: int


class _FrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class _EvaluationConfigFile(_FrozenModel):
    version: Literal[1]
    evaluation_version: str
    feature_contract_version: str
    seed: int = Field(ge=0)

    @field_validator("version", mode="before")
    @classmethod
    def _strict_version(cls, value: object) -> object:
        if type(value) is not int or value != 1:
            raise ValueError("must be integer 1")
        return value

    @field_validator("evaluation_version", "feature_contract_version")
    @classmethod
    def _semantic_version(cls, value: str) -> str:
        if _VERSION_PATTERN.fullmatch(value) is None:
            raise ValueError("must match ^\\d+\\.\\d+\\.\\d+$")
        return value


class _UniqueKeyLoader(yaml.SafeLoader):  # type: ignore[misc]
    """Safe YAML loader that rejects duplicate mapping keys."""


def _construct_unique_mapping(
    loader: _UniqueKeyLoader,
    node: yaml.nodes.MappingNode,
    deep: bool = False,
) -> dict[object, object]:
    mapping: dict[object, object] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                None,
                None,
                "duplicate mapping key",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def _load_yaml_mapping(
    path: Path,
    *,
    missing_code: str,
    missing_message: str,
    malformed_code: str,
    malformed_message: str,
    invalid_code: str,
    invalid_message: str,
) -> dict[str, object]:
    if not path.is_file():
        raise EvaluationConfigError(missing_message, code=missing_code)
    try:
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)
    except (OSError, yaml.YAMLError):
        raise EvaluationConfigError(malformed_message, code=malformed_code) from None
    except UnicodeError:
        raise EvaluationConfigError(malformed_message, code=malformed_code) from None
    if not isinstance(raw, dict) or not all(isinstance(key, str) for key in raw):
        raise EvaluationConfigError(invalid_message, code=invalid_code)
    return {str(key): value for key, value in raw.items()}


def load_evaluation_config(path: Path) -> EvaluationConfig:
    """Load and validate ``config/anomaly_evaluation.yaml`` atomically."""
    raw = _load_yaml_mapping(
        path,
        missing_code="EVALUATION_CONFIG_MISSING",
        missing_message="Evaluation configuration file not found.",
        malformed_code="EVALUATION_CONFIG_MALFORMED",
        malformed_message="Evaluation configuration contains malformed YAML.",
        invalid_code="EVALUATION_CONFIG_INVALID",
        invalid_message="Evaluation configuration must contain a top-level mapping.",
    )
    try:
        parsed = _EvaluationConfigFile.model_validate(raw)
    except ValidationError as exc:
        summary = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors(include_input=False, include_url=False)
        )
        raise EvaluationConfigError(
            f"Evaluation configuration is invalid: {summary}",
            code="EVALUATION_CONFIG_INVALID",
        ) from None
    return EvaluationConfig(
        version=parsed.version,
        evaluation_version=parsed.evaluation_version,
        feature_contract_version=parsed.feature_contract_version,
        seed=parsed.seed,
    )


def load_d04_gate(path: Path) -> GateApproval:
    """Load the human-owned D-04 decision; absence approves no use case.

    An absent record is represented as ``recorded=False`` with an empty
    approved set. The execution plan additionally requires the human decision
    to be recorded before this stage runs; the evaluator's runtime contract
    treats both absent and explicitly empty records as deterministic-only
    closure.
    """
    if not path.exists():
        return GateApproval(
            recorded=False,
            approval_reference=None,
            approval_date=None,
            approved_use_cases=(),
        )
    if not path.is_file():
        raise EvaluationGateError(
            "D-04 approval record is not a regular file.",
            code="EVALUATION_GATE_INVALID",
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise EvaluationGateError(
            "D-04 approval record contains malformed JSON.",
            code="EVALUATION_GATE_MALFORMED",
        ) from None
    if not isinstance(raw, dict):
        raise EvaluationGateError(
            "D-04 approval record must be a JSON object.",
            code="EVALUATION_GATE_INVALID",
        )
    if set(raw) != _GATE_KEYS:
        raise EvaluationGateError(
            "D-04 approval record must contain exactly approval_reference, "
            "approval_date, and approved_use_cases.",
            code="EVALUATION_GATE_INVALID",
        )

    reference = raw["approval_reference"]
    if not isinstance(reference, str) or not reference.strip():
        raise EvaluationGateError(
            "D-04 approval_reference must be a non-empty string.",
            code="EVALUATION_GATE_INVALID",
        )

    raw_date = raw["approval_date"]
    if not isinstance(raw_date, str):
        raise EvaluationGateError(
            "D-04 approval_date must be an ISO date string.",
            code="EVALUATION_GATE_INVALID",
        )
    try:
        approved_on = date.fromisoformat(raw_date)
    except ValueError:
        raise EvaluationGateError(
            "D-04 approval_date must be a valid ISO calendar date.",
            code="EVALUATION_GATE_INVALID",
        ) from None

    raw_use_cases = raw["approved_use_cases"]
    if not isinstance(raw_use_cases, list) or not all(
        isinstance(item, str) for item in raw_use_cases
    ):
        raise EvaluationGateError(
            "D-04 approved_use_cases must be a list of supported use-case names.",
            code="EVALUATION_GATE_INVALID",
        )
    approved: list[UseCase] = []
    seen: set[UseCase] = set()
    for name in raw_use_cases:
        try:
            use_case = UseCase(name)
        except ValueError:
            raise EvaluationGateError(
                "D-04 approved_use_cases contains an unsupported use case.",
                code="EVALUATION_GATE_INVALID",
            ) from None
        if use_case in seen:
            raise EvaluationGateError(
                "D-04 approved_use_cases contains a duplicate use case.",
                code="EVALUATION_GATE_INVALID",
            )
        seen.add(use_case)
        approved.append(use_case)

    return GateApproval(
        recorded=True,
        approval_reference=reference.strip(),
        approval_date=approved_on,
        approved_use_cases=tuple(approved),
    )


def _parse_contamination(value: object) -> str:
    if isinstance(value, bool):
        raise ValueError("contamination must be 'auto' or a number in (0, 0.5]")
    if isinstance(value, str):
        if value == "auto":
            return "auto"
        if _DECIMAL_PATTERN.fullmatch(value) is None:
            raise ValueError("contamination must be 'auto' or a decimal in (0, 0.5]")
        try:
            parsed = Decimal(value)
        except InvalidOperation:
            raise ValueError("contamination must be 'auto' or a decimal in (0, 0.5]") from None
    elif isinstance(value, (int, float)):
        try:
            parsed = Decimal(str(value))
        except InvalidOperation:
            raise ValueError("contamination must be 'auto' or a number in (0, 0.5]") from None
        if not parsed.is_finite():
            raise ValueError("contamination must be 'auto' or a finite number in (0, 0.5]")
    else:
        raise ValueError("contamination must be 'auto' or a number in (0, 0.5]")
    if not Decimal(0) < parsed <= Decimal("0.5"):
        raise ValueError("contamination must be in (0, 0.5]")
    normalized = parsed.normalize()
    return format(normalized, "f")


def load_model_hyperparameters(path: Path) -> ModelHyperparameters:
    """Load canonical Isolation Forest hyperparameters from ``params.yaml``."""
    raw = _load_yaml_mapping(
        path,
        missing_code="EVALUATION_PARAMS_MISSING",
        missing_message="Canonical model parameters file not found.",
        malformed_code="EVALUATION_PARAMS_MALFORMED",
        malformed_message="Canonical model parameters contain malformed YAML.",
        invalid_code="EVALUATION_PARAMS_INVALID",
        invalid_message="Canonical model parameters must contain a top-level mapping.",
    )
    if set(raw) != _PARAMS_TOP_KEYS:
        raise EvaluationConfigError(
            "Canonical model parameters must contain only isolation_forest.",
            code="EVALUATION_PARAMS_INVALID",
        )
    nested = raw["isolation_forest"]
    if not isinstance(nested, dict) or not all(isinstance(key, str) for key in nested):
        raise EvaluationConfigError(
            "isolation_forest must be a mapping of hyperparameters.",
            code="EVALUATION_PARAMS_INVALID",
        )
    if set(nested) != _PARAMS_HYPERPARAMETER_KEYS:
        raise EvaluationConfigError(
            "isolation_forest must contain exactly n_estimators and contamination.",
            code="EVALUATION_PARAMS_INVALID",
        )

    n_estimators = nested["n_estimators"]
    if isinstance(n_estimators, bool) or not isinstance(n_estimators, int):
        raise EvaluationConfigError(
            "isolation_forest.n_estimators must be a positive integer.",
            code="EVALUATION_PARAMS_INVALID",
        )
    if n_estimators <= 0:
        raise EvaluationConfigError(
            "isolation_forest.n_estimators must be a positive integer.",
            code="EVALUATION_PARAMS_INVALID",
        )
    try:
        contamination = _parse_contamination(nested["contamination"])
    except ValueError as exc:
        raise EvaluationConfigError(
            f"isolation_forest.contamination is invalid: {exc}",
            code="EVALUATION_PARAMS_INVALID",
        ) from None

    return ModelHyperparameters(
        n_estimators=n_estimators,
        contamination=contamination,
    )
