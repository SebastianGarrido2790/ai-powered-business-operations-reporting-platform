"""Asynchronous deterministic anomaly detection worker handler.

Governed by:
- SDD 003 FR-AP-08..17 / plan §1.4: one job evaluates one detection month
  for all three use cases via the `002` pure engine, persists every result,
  and maps failures to sanitized permanent/transient job errors.
- INV-008 / INV-009: worker-only execution, idempotent snapshot replacement.
- INV-014: evidence carries job, correlation, origin, and baseline lineage.
- INV-016: no raw payloads, configuration values, secrets, or stack traces in
  job errors or structured logs.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from sqlalchemy.exc import SQLAlchemyError

from app.core.logging import get_logger
from app.core.persistence.job_store import JobClaim
from app.modules.sourcing.analytics.inputs import CuratedInputs
from app.modules.sourcing.anomaly import (
    DETECTION_METHOD,
    AnomalyContractError,
    AnomalyThresholdCatalog,
    AnomalyThresholdConfigError,
    ClassificationResult,
    Observation,
    UseCase,
    classify,
    load_anomaly_threshold_catalog,
    measure,
)
from app.modules.sourcing.kpi.errors import KpiContractError
from app.workers.dispatcher import PermanentJobError, TransientJobError

from .extraction import ExtractedObservation, ExtractedObservations, extract_observations
from .store import PostgresAnomalyStore, SignalRow, summarize_rows

logger = get_logger("app.modules.sourcing.anomaly_runtime.handler")

DEFAULT_CATALOG_PATH: Final[Path] = Path("config/anomaly_thresholds.yaml")

_ERROR_JOB_INVALID: Final[str] = "ANOMALY_JOB_INVALID"
_ERROR_CONFIG_INVALID: Final[str] = "ANOMALY_CONFIG_INVALID"
_ERROR_CONTRACT_INVALID: Final[str] = "ANOMALY_CONTRACT_INVALID"
_ERROR_DATABASE: Final[str] = "ANOMALY_DATABASE_ERROR"
_ERROR_INTERNAL: Final[str] = "ANOMALY_INTERNAL_ERROR"


class AnomalyDetectionHandler:
    """Callable worker handler registered as `sourcing.anomaly_detection`."""

    def __init__(
        self,
        *,
        store: PostgresAnomalyStore,
        read_inputs: Callable[[], CuratedInputs],
        catalog_path: Path = DEFAULT_CATALOG_PATH,
    ) -> None:
        self._store = store
        self._read_inputs = read_inputs
        self._catalog_path = catalog_path

    def __call__(self, claim: JobClaim) -> dict[str, Any]:
        try:
            detection_period = _detection_period_from_payload(claim.payload)
        except PermanentJobError:
            _log(claim, None, None, "invalid_job")
            raise

        try:
            recorded = self._store.find_replay_summary(
                job_id=claim.job_id,
                detection_period=detection_period,
                detection_method=DETECTION_METHOD,
            )
        except SQLAlchemyError as exc:
            _log(claim, detection_period, None, "database_error")
            raise TransientJobError(_ERROR_DATABASE) from exc
        except Exception as exc:  # pragma: no cover - defensive worker boundary
            _log(claim, detection_period, None, "internal_error")
            raise PermanentJobError(_ERROR_INTERNAL) from exc
        if recorded is not None:
            _log(claim, detection_period, recorded, "replayed")
            return recorded

        try:
            catalog = load_anomaly_threshold_catalog(self._catalog_path)
        except AnomalyThresholdConfigError as exc:
            _log(claim, detection_period, None, "invalid_config")
            raise PermanentJobError(_ERROR_CONFIG_INVALID) from exc
        except PermanentJobError:
            raise
        except Exception as exc:  # pragma: no cover - defensive config boundary
            _log(claim, detection_period, None, "invalid_config")
            raise PermanentJobError(_ERROR_CONFIG_INVALID) from exc

        try:
            inputs = self._read_inputs()
            extracted = extract_observations(inputs, detection_period)
            rows = self._classify_rows(claim, detection_period, extracted, catalog)
            self._store.replace_snapshot(
                detection_period=detection_period,
                detection_method=DETECTION_METHOD,
                rows=rows,
            )
            summary = summarize_rows(
                rows,
                job_id=claim.job_id,
                detection_period=detection_period,
                detection_method=DETECTION_METHOD,
            )
        except PermanentJobError:
            raise
        except AnomalyContractError as exc:
            outcome = (
                "invalid_job" if exc.code == "ANOMALY_USE_CASE_UNSUPPORTED" else "invalid_contract"
            )
            _log(claim, detection_period, None, outcome)
            code = _ERROR_JOB_INVALID if outcome == "invalid_job" else _ERROR_CONTRACT_INVALID
            raise PermanentJobError(code) from exc
        except KpiContractError as exc:
            _log(claim, detection_period, None, "invalid_contract")
            raise PermanentJobError(_ERROR_CONTRACT_INVALID) from exc
        except SQLAlchemyError as exc:
            _log(claim, detection_period, None, "database_error")
            raise TransientJobError(_ERROR_DATABASE) from exc
        except Exception as exc:  # pragma: no cover - defensive worker boundary
            _log(claim, detection_period, None, "internal_error")
            raise PermanentJobError(_ERROR_INTERNAL) from exc

        _log(claim, detection_period, summary, "succeeded")
        return summary

    def _classify_rows(
        self,
        claim: JobClaim,
        detection_period: date,
        extracted: ExtractedObservations,
        catalog: AnomalyThresholdCatalog,
    ) -> tuple[SignalRow, ...]:
        rows: list[SignalRow] = []
        for use_case in UseCase:
            candidates = extracted.for_use_case(use_case)
            observations = [item.observation for item in candidates]
            results = classify(use_case, detection_period, observations, catalog)
            lineage = {item.observation.entity_id: item for item in candidates}
            for result in results:
                item = lineage.get(result.entity_id)
                if item is None:
                    raise AnomalyContractError(
                        code="ANOMALY_CONTRACT_VIOLATION",
                        message="Engine returned an observation outside the supplied set.",
                    )
                rows.append(
                    _signal_row(
                        claim=claim,
                        detection_period=detection_period,
                        use_case=use_case,
                        item=item,
                        result=result,
                    )
                )
        return tuple(rows)


def _detection_period_from_payload(payload: Mapping[str, Any]) -> date:
    if not isinstance(payload, Mapping):
        raise PermanentJobError(_ERROR_JOB_INVALID)
    submitted_by = payload.get("submitted_by")
    if not isinstance(submitted_by, str) or not submitted_by.strip():
        raise PermanentJobError(_ERROR_JOB_INVALID)
    raw_period = payload.get("detection_period")
    if not isinstance(raw_period, str):
        raise PermanentJobError(_ERROR_JOB_INVALID)
    try:
        parsed = date.fromisoformat(raw_period)
    except ValueError as exc:
        raise PermanentJobError(_ERROR_JOB_INVALID) from exc
    if parsed.day != 1 or parsed.isoformat() != raw_period:
        raise PermanentJobError(_ERROR_JOB_INVALID)
    return parsed


def _signal_row(
    *,
    claim: JobClaim,
    detection_period: date,
    use_case: UseCase,
    item: ExtractedObservation,
    result: ClassificationResult,
) -> SignalRow:
    return SignalRow(
        use_case=result.use_case.value,
        entity_type=result.entity_type,
        entity_id=uuid.UUID(result.entity_id),
        supplier_id=uuid.UUID(result.supplier_id),
        detection_period=detection_period,
        classification=result.classification.value,
        severity=result.severity.value,
        deviation_value=result.deviation_value,
        baseline_value=result.baseline_value,
        baseline_basis=(None if result.baseline_basis is None else result.baseline_basis.value),
        detection_method=result.detection_method,
        detection_version=result.detection_version,
        evidence=_evidence(
            result=result,
            observation=item.observation,
            origin_source_id=item.origin_source_id,
            job_id=claim.job_id,
            correlation_id=claim.correlation_id,
            use_case=use_case,
        ),
    )


def _evidence(
    *,
    result: ClassificationResult,
    observation: Observation,
    origin_source_id: str,
    job_id: uuid.UUID,
    correlation_id: str | None,
    use_case: UseCase,
) -> dict[str, Any]:
    baseline = result.evidence
    return {
        "job_id": str(job_id),
        "correlation_id": correlation_id,
        "origin_source_id": origin_source_id,
        "observed_metric": _decimal_text(measure(use_case, observation)),
        "window_start": baseline.window_start.isoformat(),
        "window_end": baseline.window_end.isoformat(),
        "multiplier": _decimal_text(baseline.multiplier),
        "minimum_samples": baseline.minimum_samples,
        "sample_count": baseline.sample_count,
        "supplier_sample_count": baseline.supplier_sample_count,
        "category_sample_count": baseline.category_sample_count,
        "mean": _decimal_text(baseline.mean),
        "sample_standard_deviation": _decimal_text(baseline.sample_standard_deviation),
        "standardized_deviation": _decimal_text(baseline.standardized_deviation),
    }


def _decimal_text(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return format(value, "f")


def _log(
    claim: JobClaim,
    detection_period: date | None,
    summary: Mapping[str, Any] | None,
    outcome: str,
) -> None:
    signal_count = 0 if summary is None else int(summary.get("signal_count", 0))
    counts = None if summary is None else summary.get("counts")
    logger.info(
        "anomaly_detection",
        job_id=str(claim.job_id),
        correlation_id=claim.correlation_id,
        detection_period=(None if detection_period is None else detection_period.isoformat()),
        signal_count=signal_count,
        counts=counts,
        outcome=outcome,
    )


__all__ = [
    "DEFAULT_CATALOG_PATH",
    "AnomalyDetectionHandler",
]
