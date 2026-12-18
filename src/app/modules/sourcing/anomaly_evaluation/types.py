"""Immutable domain types for offline ML candidate evaluation.

Governed by:
- SDD 004 FR-ML-01..18; AC-01..10; spec section 4 result contract.
- M4-D04 gate, M4-D05 threshold, M4-D06 boundary with 005.
- INV-003 and INV-010: deterministic, pure types; no I/O or clock.
- INV-014: provenance records the declared inputs and configuration.

These records carry no database identity and perform no evaluation logic.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from ..config.anomaly_thresholds import UseCase


class Outcome(StrEnum):
    """Evaluation outcome for one D-04-approved use case."""

    CLEARS_THRESHOLD = "CLEARS_THRESHOLD"
    DOES_NOT_CLEAR_THRESHOLD = "DOES_NOT_CLEAR_THRESHOLD"
    NOT_EVALUATED = "NOT_EVALUATED"


@dataclass(frozen=True)
class ConfusionCounts:
    """Binary confusion counts on the matched evaluation set."""

    true_positive: int = 0
    false_positive: int = 0
    false_negative: int = 0
    true_negative: int = 0

    def __post_init__(self) -> None:
        for value in (
            self.true_positive,
            self.false_positive,
            self.false_negative,
            self.true_negative,
        ):
            if value < 0:
                raise ValueError("confusion counts must be non-negative")

    @property
    def total(self) -> int:
        return self.true_positive + self.false_positive + self.false_negative + self.true_negative


@dataclass(frozen=True)
class MetricSet:
    """Exact point-estimate metrics; ``None`` means the denominator was zero."""

    precision: Decimal | None
    recall: Decimal | None
    f1: Decimal | None


@dataclass(frozen=True)
class MethodResult:
    """Confusion counts and metrics for one method on the matched set."""

    counts: ConfusionCounts
    metrics: MetricSet


@dataclass(frozen=True)
class ThresholdCheck:
    """Explicit D-05 threshold comparison against the deterministic baseline."""

    precision_at_least_baseline: bool
    recall_at_least_baseline: bool
    f1_uplift_at_least_5pp: bool
    f1_uplift: Decimal | None

    @property
    def passed(self) -> bool:
        return (
            self.precision_at_least_baseline
            and self.recall_at_least_baseline
            and self.f1_uplift_at_least_5pp
        )


@dataclass(frozen=True)
class ExclusionCounts:
    """Records excluded from the matched metric comparison, counted separately."""

    insufficient_data: int
    ineligible: int

    def __post_init__(self) -> None:
        if self.insufficient_data < 0 or self.ineligible < 0:
            raise ValueError("exclusion counts must be non-negative")


@dataclass(frozen=True)
class ModelHyperparameters:
    """Canonical Isolation Forest hyperparameters from ``params.yaml``."""

    n_estimators: int
    contamination: str

    def __post_init__(self) -> None:
        if isinstance(self.n_estimators, bool) or self.n_estimators <= 0:
            raise ValueError("n_estimators must be a positive integer")
        if self.contamination != "auto":
            try:
                parsed = Decimal(self.contamination)
            except Exception as exc:  # pragma: no cover - defensive
                raise ValueError("contamination must be 'auto' or a decimal") from exc
            if not Decimal(0) < parsed <= Decimal("0.5"):
                raise ValueError("contamination must be in (0, 0.5]")


@dataclass(frozen=True)
class EvaluationProvenance:
    """Declared inputs and configuration recorded with every result."""

    dataset_id: str
    manifest_parameters_hash: str
    evaluation_version: str
    feature_contract_version: str
    seed: int
    baseline_detection_version: str
    model_name: str
    hyperparameters: ModelHyperparameters | None


@dataclass(frozen=True)
class EvaluationResult:
    """Complete per-use-case result envelope matching spec section 4."""

    use_case: UseCase
    approval_status: str
    outcome: Outcome
    evaluated_period_start: date | None
    evaluated_period_end: date | None
    evaluated_month_count: int
    matched_count: int
    exclusions: ExclusionCounts
    baseline: MethodResult
    candidate: MethodResult
    threshold_check: ThresholdCheck
    reason: str | None
    provenance: EvaluationProvenance


@dataclass(frozen=True)
class GateApproval:
    """Recorded D-04 human decision; absent or empty approves no use case."""

    recorded: bool
    approval_reference: str | None
    approval_date: date | None
    approved_use_cases: tuple[UseCase, ...]


@dataclass(frozen=True)
class EvaluationRun:
    """Run-level gate state, provenance, and per-use-case results."""

    gate: GateApproval
    results: tuple[EvaluationResult, ...]
    provenance: EvaluationProvenance
