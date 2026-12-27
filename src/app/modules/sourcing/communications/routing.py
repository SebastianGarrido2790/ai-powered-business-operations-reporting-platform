"""Atomic routing-policy loader and pure composite routing rule (FR-CI-06).

Governed by D-06.1: routing is deterministic code over config, never model
confidence alone. The loader validates the whole YAML atomically and the
policy is immutable with a content hash for traceability.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Final

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.modules.sourcing.communications.taxonomy import Intent

_VERSION_PATTERN: Final[re.Pattern[str]] = re.compile(r"^\d+\.\d+\.\d+$")


class RoutingConfigError(ValueError):
    """Routing policy file is missing, malformed, or inconsistent."""


class RoutingPolicyConfig(BaseModel):
    """Raw validated routing config (file shape)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    consequential_intents: tuple[str, ...]
    po_requiring_intents: tuple[str, ...]
    advisory_confidence_threshold: Decimal = Field(ge=0, le=1)

    @field_validator("version")
    @classmethod
    def _version_shape(cls, value: str) -> str:
        if not _VERSION_PATTERN.match(value):
            raise ValueError("version must be MAJOR.MINOR.PATCH")
        return value

    @model_validator(mode="after")
    def _known_intents(self) -> RoutingPolicyConfig:
        known = {intent.value for intent in Intent}
        for field_name in ("consequential_intents", "po_requiring_intents"):
            unknown = set(getattr(self, field_name)) - known
            if unknown:
                raise ValueError(f"{field_name} contains unknown intents: {sorted(unknown)}")
        return self


class RoutingPolicy:
    """Immutable composite routing policy with content hash."""

    def __init__(self, config: RoutingPolicyConfig, config_hash: str) -> None:
        self.config = config
        self.config_hash = config_hash
        self.consequential_intents = frozenset(config.consequential_intents)
        self.po_requiring_intents = frozenset(config.po_requiring_intents)
        self.threshold = config.advisory_confidence_threshold

    def route(
        self,
        *,
        intent: str,
        entity_resolution: Mapping[str, object],
        validation_checks: Mapping[str, object],
        advisory_confidence: Decimal | None,
    ) -> tuple[bool, list[str]]:
        """Return ``(requires_review, reasons)`` per FR-CI-06 (pure, deterministic)."""
        reasons: list[str] = []
        if intent == Intent.OTHER_UNKNOWN.value:
            reasons.append("other_unknown_intent")
        if intent in self.consequential_intents:
            reasons.append("consequential_intent")
        for outcome in entity_resolution.values():
            if outcome is not None and outcome != "MATCHED":
                reasons.append(f"entity_resolution_not_matched:{outcome}")
                break
        if validation_checks.get("passed") is False:
            reasons.append("deterministic_check_failed")
        if advisory_confidence is not None and advisory_confidence < self.threshold:
            reasons.append("advisory_confidence_below_threshold")
        return (bool(reasons), reasons)


def load_routing_policy(path: Path) -> RoutingPolicy:
    """Load and atomically validate ``ai_routing.yaml``."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise RoutingConfigError(f"routing policy not readable: {path.name}") from exc
    try:
        parsed = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise RoutingConfigError("routing policy is not valid YAML") from exc
    if not isinstance(parsed, Mapping):
        raise RoutingConfigError("routing policy must be a mapping")
    threshold_raw = parsed.get("advisory_confidence_threshold")
    if isinstance(threshold_raw, float):
        parsed = dict(parsed)
        parsed["advisory_confidence_threshold"] = str(threshold_raw)
    try:
        config = RoutingPolicyConfig.model_validate(parsed)
    except Exception as exc:  # pydantic ValidationError
        raise RoutingConfigError(f"routing policy invalid: {exc}") from exc
    config_hash = "sha256:" + hashlib.sha256(raw).hexdigest()
    return RoutingPolicy(config, config_hash)


__all__ = [
    "RoutingConfigError",
    "RoutingPolicy",
    "RoutingPolicyConfig",
    "load_routing_policy",
]
