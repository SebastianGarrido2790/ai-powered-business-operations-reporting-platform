"""Declarative anomaly threshold catalog models, loader, and version identity.

Governed by:
- M4-D02/D-02.1: deterministic baseline thresholds are Sourcing-owned
  configuration, not code constants, with one entry per use case.
- FR-BL-17..20; AC-08, AC-09.
- INV-003: authoritative rules are deterministic and inspectable.
- INV-016: configuration contains no secrets; diagnostics are sanitized.
- ADR-009: classification is deterministic code, not a model or workflow prompt.

The catalog is immutable. Loading validates the whole file atomically and
raises `AnomalyThresholdConfigError` with a stable code on any failure; it
never falls back to defaults or partially applies entries.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Final, Literal

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from app.modules.sourcing.ingestion.record_key import canonical_json

RULES_VERSION: Final = "1.0.0"

_CATALOG_VERSION_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d+\.\d+\.\d+$")
_DECIMAL_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d+(\.\d+)?$")
_ZERO: Final = Decimal(0)


class AnomalyThresholdConfigError(Exception):
    """The anomaly threshold catalog is missing, malformed, or inconsistent.

    `code` is a stable diagnostic token safe to expose. The message names the
    failing field path when available and never includes raw values, file
    paths, or stack traces.
    """

    def __init__(self, message: str, *, code: str = "ANOMALY_CONFIG_INVALID") -> None:
        self.code = code
        super().__init__(message)


class UseCase(StrEnum):
    """Closed set of deterministic anomaly use cases."""

    PRICE_DEVIATION = "price_deviation"
    LEAD_TIME = "lead_time"
    RESPONSE_TIME = "response_time"


class FallbackBehavior(StrEnum):
    """Closed set of supported baseline fallback behaviors."""

    CATEGORY_THEN_INSUFFICIENT = "category_then_insufficient"


class _FrozenModel(BaseModel):
    """Immutable model base that rejects undeclared keys."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class AnomalyThresholdRule(_FrozenModel):
    """One validated per-use-case threshold entry."""

    use_case: UseCase
    multiplier: Decimal
    minimum_samples: int
    fallback: FallbackBehavior

    @field_validator("multiplier", mode="before")
    @classmethod
    def _string_decimal_multiplier(cls, value: object) -> Decimal:
        if isinstance(value, bool) or not isinstance(value, str):
            raise ValueError("must be a decimal string")
        if _DECIMAL_PATTERN.fullmatch(value) is None:
            raise ValueError("must match ^\\d+(\\.\\d+)?$")
        try:
            parsed = Decimal(value)
        except InvalidOperation:
            raise ValueError("must be a decimal string") from None
        if parsed <= _ZERO:
            raise ValueError("must be greater than 0")
        return parsed

    @field_validator("minimum_samples", mode="before")
    @classmethod
    def _positive_integer(cls, value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("must be a positive integer")
        if value <= 0:
            raise ValueError("must be greater than 0")
        return value


class _AnomalyFile(_FrozenModel):
    """Raw `config/anomaly_thresholds.yaml` shape before identity is derived."""

    version: Literal[1]
    catalog_version: str
    thresholds: tuple[AnomalyThresholdRule, ...]

    @field_validator("catalog_version")
    @classmethod
    def _valid_catalog_version(cls, value: str) -> str:
        if _CATALOG_VERSION_PATTERN.fullmatch(value) is None:
            raise ValueError("must match ^\\d+\\.\\d+\\.\\d+$")
        return value


class AnomalyThresholdCatalog(_FrozenModel):
    """Immutable threshold catalog indexed by use case with version identity."""

    version: Literal[1]
    catalog_version: str
    thresholds: tuple[AnomalyThresholdRule, ...]
    catalog_hash: str
    detection_version: str

    @model_validator(mode="after")
    def _complete_unique_use_cases(self) -> AnomalyThresholdCatalog:
        present = [rule.use_case for rule in self.thresholds]
        if len(present) != len(set(present)):
            raise ValueError("use_case values must be unique")
        missing = [use_case for use_case in UseCase if use_case not in set(present)]
        if missing:
            raise ValueError("thresholds must cover every supported use case")
        return self

    def require(self, use_case: UseCase) -> AnomalyThresholdRule:
        """Return the configured rule for `use_case` or reject it explicitly."""
        for rule in self.thresholds:
            if rule.use_case is use_case:
                return rule
        raise KeyError(use_case)


def compute_catalog_identity(
    catalog_version: str, thresholds: Sequence[AnomalyThresholdRule]
) -> tuple[str, str]:
    """Return `(catalog_hash, detection_version)` for an order-independent rule set."""
    ordered = sorted(thresholds, key=lambda rule: rule.use_case.value)
    payload = {"thresholds": [rule.model_dump(mode="json") for rule in ordered]}
    digest = hashlib.sha256(canonical_json(payload)).hexdigest()
    return digest, f"{RULES_VERSION}+{catalog_version}+{digest[:12]}"


def load_anomaly_threshold_catalog(path: Path) -> AnomalyThresholdCatalog:
    """Load, validate, and freeze the anomaly threshold catalog atomically."""
    if not path.is_file():
        raise AnomalyThresholdConfigError(
            "Anomaly threshold configuration file not found.",
            code="ANOMALY_CONFIG_MISSING",
        )

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise AnomalyThresholdConfigError(
            "Anomaly threshold configuration contains malformed YAML.",
            code="ANOMALY_CONFIG_MALFORMED",
        ) from exc

    if not isinstance(raw, dict):
        raise AnomalyThresholdConfigError(
            "Anomaly threshold configuration must contain a top-level mapping.",
            code="ANOMALY_CONFIG_INVALID",
        )

    try:
        file_model = _AnomalyFile.model_validate(raw)
    except ValidationError as exc:
        summary = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors(include_input=False, include_url=False)
        )
        raise AnomalyThresholdConfigError(
            f"Anomaly threshold configuration is invalid: {summary}",
            code="ANOMALY_CONFIG_INVALID",
        ) from exc

    try:
        catalog_hash, detection_version = compute_catalog_identity(
            file_model.catalog_version, file_model.thresholds
        )
        return AnomalyThresholdCatalog(
            version=file_model.version,
            catalog_version=file_model.catalog_version,
            thresholds=file_model.thresholds,
            catalog_hash=catalog_hash,
            detection_version=detection_version,
        )
    except ValidationError as exc:
        summary = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors(include_input=False, include_url=False)
        )
        raise AnomalyThresholdConfigError(
            f"Anomaly threshold catalog is invalid: {summary}",
            code="ANOMALY_CONFIG_INVALID",
        ) from exc
