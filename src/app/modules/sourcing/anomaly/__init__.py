"""Public exports for deterministic anomaly baseline classification."""

from ..config.anomaly_thresholds import (
    AnomalyThresholdCatalog,
    AnomalyThresholdConfigError,
    AnomalyThresholdRule,
    FallbackBehavior,
    load_anomaly_threshold_catalog,
)
from .baseline import (
    BaselineResolution,
    BaselineStats,
    TrailingWindow,
    compute_statistics,
    detection_month_bounds,
    resolve_baseline,
    trailing_window,
)
from .classifier import ClassificationOutcome, classify_value
from .engine import DETECTION_METHOD, classify
from .errors import AnomalyContractError
from .metrics import (
    delivery_delay_days,
    event_date,
    measure,
    price_deviation,
    response_days,
)
from .types import (
    ENTITY_TYPE_BY_USE_CASE,
    BaselineBasis,
    BaselineEvidence,
    Classification,
    ClassificationResult,
    LeadTimeObservation,
    Observation,
    PriceObservation,
    ResponseTimeObservation,
    Severity,
    UseCase,
)

__all__ = [
    "DETECTION_METHOD",
    "ENTITY_TYPE_BY_USE_CASE",
    "AnomalyContractError",
    "AnomalyThresholdCatalog",
    "AnomalyThresholdConfigError",
    "AnomalyThresholdRule",
    "BaselineBasis",
    "BaselineEvidence",
    "BaselineResolution",
    "BaselineStats",
    "Classification",
    "ClassificationOutcome",
    "ClassificationResult",
    "FallbackBehavior",
    "LeadTimeObservation",
    "Observation",
    "PriceObservation",
    "ResponseTimeObservation",
    "Severity",
    "TrailingWindow",
    "UseCase",
    "classify",
    "classify_value",
    "compute_statistics",
    "delivery_delay_days",
    "detection_month_bounds",
    "event_date",
    "load_anomaly_threshold_catalog",
    "measure",
    "price_deviation",
    "resolve_baseline",
    "response_days",
    "trailing_window",
]
