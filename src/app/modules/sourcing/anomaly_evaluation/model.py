"""Label-free candidate feature contract and Isolation Forest adapter.

Governed by:
- SDD 004 FR-ML-04, FR-ML-06, FR-ML-17; AC-03, AC-08, AC-09.
- M4-D05.1/D-06: hyperparameters come read-only from canonical ``params.yaml``.
- INV-010/INV-014: deterministic features, seed, and protocol; no artifact
  writes, no labels, no detection-month collective statistics, no runtime API.

Feature values are derived only from each observation's own measurable input
and eligible trailing-window history. Ground-truth labels are never accepted
by this module.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final, Protocol, runtime_checkable

from app.modules.sourcing.anomaly import Observation, UseCase
from app.modules.sourcing.anomaly.baseline import compute_statistics
from app.modules.sourcing.anomaly.metrics import measure

from .config import EvaluationModelError
from .types import ModelHyperparameters

MODEL_NAME: Final = "isolation_forest"


@dataclass(frozen=True)
class FeatureRow:
    """One label-free feature vector aligned to an observation entity id."""

    entity_id: str
    values: tuple[float, ...]


@runtime_checkable
class CandidateModel(Protocol):
    """Injectable offline candidate model contract."""

    def fit(
        self,
        rows: Sequence[FeatureRow],
        hyperparameters: ModelHyperparameters,
        seed: int,
    ) -> None:
        """Fit using only the supplied trailing-window feature rows."""

    def predict(self, rows: Sequence[FeatureRow]) -> tuple[bool, ...]:
        """Return Boolean anomaly predictions aligned to ``rows``."""


def build_feature_rows(
    use_case: UseCase,
    history_observations: Sequence[Observation],
    target_observations: Sequence[Observation],
) -> tuple[FeatureRow, ...]:
    """Build fixed-contract features from an observation and history only.

    The history observations define supplier/category reference statistics.
    Target observations contribute only their own measured value, never a
    collective statistic and never a label.
    """
    history_metrics = _group_metrics(use_case, history_observations)
    supplier_stats = {
        supplier: _decimal_stats(values) for supplier, values in history_metrics["supplier"].items()
    }
    category_stats = {
        category: _decimal_stats(values) for category, values in history_metrics["category"].items()
    }

    rows: list[FeatureRow] = []
    for observation in target_observations:
        metric = measure(use_case, observation)
        if metric is None:
            continue
        supplier_mean, supplier_std, supplier_count = supplier_stats.get(
            observation.supplier_id, _EMPTY_STATS
        )
        category_mean, category_std, category_count = (
            category_stats.get(observation.category, _EMPTY_STATS)
            if observation.category is not None
            else _EMPTY_STATS
        )
        supplier_z = _z_score(metric, supplier_mean, supplier_std)
        category_z = _z_score(metric, category_mean, category_std)
        rows.append(
            FeatureRow(
                entity_id=observation.entity_id,
                values=(
                    float(metric),
                    float(supplier_mean),
                    float(supplier_std),
                    float(category_mean),
                    float(category_std),
                    supplier_z,
                    category_z,
                    float(supplier_count),
                    float(category_count),
                ),
            )
        )
    return tuple(rows)


def _group_metrics(
    use_case: UseCase,
    observations: Sequence[Observation],
) -> dict[str, dict[str, list[Decimal]]]:
    supplier: dict[str, list[Decimal]] = defaultdict(list)
    category: dict[str, list[Decimal]] = defaultdict(list)
    for observation in observations:
        metric = measure(use_case, observation)
        if metric is None:
            continue
        supplier[observation.supplier_id].append(metric)
        if observation.category is not None:
            category[observation.category].append(metric)
    return {"supplier": dict(supplier), "category": dict(category)}


_EMPTY_STATS: Final[tuple[Decimal, Decimal, int]] = (Decimal(0), Decimal(0), 0)


def _decimal_stats(values: Sequence[Decimal]) -> tuple[Decimal, Decimal, int]:
    if not values:
        return _EMPTY_STATS
    if len(values) == 1:
        return values[0], Decimal(0), 1
    stats = compute_statistics(values)
    return stats.mean, stats.sample_standard_deviation, stats.sample_count


def _z_score(value: Decimal, mean: Decimal, std: Decimal) -> float:
    if std <= 0:
        return 0.0
    return float((value - mean) / std)


class IsolationForestModel:
    """Lazy optional-dependency Isolation Forest adapter."""

    def __init__(self) -> None:
        self._model: Any | None = None

    def fit(
        self,
        rows: Sequence[FeatureRow],
        hyperparameters: ModelHyperparameters,
        seed: int,
    ) -> None:
        if not rows:
            raise EvaluationModelError(
                "Isolation Forest fitting requires trailing-window feature rows.",
                code="EVALUATION_MODEL_NO_TRAINING_ROWS",
            )
        try:
            from sklearn.ensemble import IsolationForest  # type: ignore[import-untyped]
        except ImportError:
            raise EvaluationModelError(
                "Isolation Forest requires the optional 'ml' dependency group.",
                code="EVALUATION_MODEL_DEPENDENCY_MISSING",
            ) from None
        contamination: str | float = (
            "auto"
            if hyperparameters.contamination == "auto"
            else float(hyperparameters.contamination)
        )
        try:
            model = IsolationForest(
                n_estimators=hyperparameters.n_estimators,
                contamination=contamination,
                random_state=seed,
                n_jobs=1,
            )
            model.fit([list(row.values) for row in rows])
        except Exception:
            raise EvaluationModelError(
                "Isolation Forest fitting failed.",
                code="EVALUATION_MODEL_FIT_FAILED",
            ) from None
        self._model = model

    def predict(self, rows: Sequence[FeatureRow]) -> tuple[bool, ...]:
        if self._model is None:
            raise EvaluationModelError(
                "Isolation Forest must be fitted before prediction.",
                code="EVALUATION_MODEL_NOT_FITTED",
            )
        if not rows:
            return ()
        try:
            raw = self._model.predict([list(row.values) for row in rows])
        except Exception:
            raise EvaluationModelError(
                "Isolation Forest prediction failed.",
                code="EVALUATION_MODEL_PREDICT_FAILED",
            ) from None
        return tuple(int(value) == -1 for value in raw)


__all__ = [
    "MODEL_NAME",
    "CandidateModel",
    "FeatureRow",
    "IsolationForestModel",
    "build_feature_rows",
]
