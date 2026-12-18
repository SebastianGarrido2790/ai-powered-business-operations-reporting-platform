"""Thin adapter over the authoritative ``002`` deterministic baseline engine.

Governed by:
- SDD 004 FR-ML-03, FR-ML-05, FR-ML-08; AC-02, AC-03.
- M4-D02/D-02.1 and INV-003/INV-010: the deterministic engine remains the
  single authority for baseline rules; evaluation never re-implements them.

The adapter only forwards already-extracted eligible observations and the
validated threshold catalog to ``anomaly.engine.classify``.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from app.modules.sourcing.anomaly import Classification, ClassificationResult, Observation, UseCase
from app.modules.sourcing.anomaly.engine import classify
from app.modules.sourcing.config.anomaly_thresholds import AnomalyThresholdCatalog


def classify_month(
    *,
    use_case: UseCase,
    detection_month: date,
    observations: Sequence[Observation],
    catalog: AnomalyThresholdCatalog,
) -> tuple[ClassificationResult, ...]:
    """Return exact ``002`` classifications for one use case and month."""
    return classify(use_case, detection_month, observations, catalog)


def is_matched_classification(result: ClassificationResult) -> bool:
    """Return whether a deterministic classification is scoreable."""
    return result.classification in {Classification.ANOMALY, Classification.NORMAL}


__all__ = ["classify_month", "is_matched_classification"]
