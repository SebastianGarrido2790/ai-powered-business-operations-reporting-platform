"""Idempotent submission of asynchronous anomaly detection jobs.

Governed by:
- SDD 003 FR-AP-18..20 / plan §1.5: validate caller-scoped input, namespace
  the idempotency key, reject keys owned by another job type, and create a
  `QUEUED` detection job without executing detection inline.
- INV-008 / INV-009: durable asynchronous job submission.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Callable
from datetime import date
from typing import Final, Protocol

from app.core.persistence.job_store import JobRecord

_JOB_TYPE: Final[str] = "sourcing.anomaly_detection"
_MONTH_PATTERN: Final[re.Pattern[str]] = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


class AnomalyDetectionJobStore(Protocol):
    def create_job(
        self,
        job_type: str,
        payload: dict[str, object],
        *,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> JobRecord: ...

    def get_job_by_idempotency_key(self, key: str) -> JobRecord | None: ...


class AnomalyDetectionSubmissionError(ValueError):
    """Invalid anomaly detection submission input."""


class AnomalyDetectionSubmissionService:
    """Create one detection job per caller and client idempotency key."""

    def __init__(
        self,
        job_store: AnomalyDetectionJobStore,
        *,
        nonce_factory: Callable[[], uuid.UUID] = uuid.uuid4,
    ) -> None:
        self._job_store = job_store
        self._nonce_factory = nonce_factory

    def submit(
        self,
        *,
        submitted_by: str,
        idempotency_key: str,
        detection_period: str,
        correlation_id: str | None = None,
    ) -> tuple[JobRecord, bool]:
        actor = _required_text(submitted_by, "submitted_by", 255)
        key = _required_text(idempotency_key, "idempotency_key", 255)
        correlation = (
            None
            if correlation_id is None
            else _required_text(correlation_id, "correlation_id", 100)
        )
        period = parse_detection_period(detection_period)

        namespaced_key = _namespaced_key(actor, key)
        existing = self._job_store.get_job_by_idempotency_key(namespaced_key)
        if existing is not None:
            if existing.job_type != _JOB_TYPE:
                raise AnomalyDetectionSubmissionError("Idempotency key belongs to another job.")
            return existing, False

        nonce = str(self._nonce_factory())
        payload: dict[str, object] = {
            "submitted_by": actor,
            "detection_period": period.isoformat(),
            "_submission_nonce": nonce,
        }
        job = self._job_store.create_job(
            _JOB_TYPE,
            payload,
            idempotency_key=namespaced_key,
            correlation_id=correlation,
        )
        if job.job_type != _JOB_TYPE:
            raise AnomalyDetectionSubmissionError("Idempotency key belongs to another job.")
        return job, job.payload.get("_submission_nonce") == nonce


def parse_detection_period(value: str) -> date:
    """Validate `YYYY-MM` and return the first day of that calendar month."""
    if not isinstance(value, str):
        raise AnomalyDetectionSubmissionError("detection_period must be YYYY-MM.")
    match = _MONTH_PATTERN.fullmatch(value)
    if match is None:
        raise AnomalyDetectionSubmissionError("detection_period must be YYYY-MM.")
    year = int(match.group(1))
    month = int(match.group(2))
    try:
        return date(year, month, 1)
    except ValueError as exc:
        raise AnomalyDetectionSubmissionError("detection_period must be YYYY-MM.") from exc


def _required_text(value: str, field: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise AnomalyDetectionSubmissionError(f"{field} must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise AnomalyDetectionSubmissionError(f"{field} must not be blank.")
    if len(cleaned) > max_length:
        raise AnomalyDetectionSubmissionError(f"{field} exceeds the maximum length.")
    return cleaned


def _namespaced_key(subject: str, key: str) -> str:
    digest = hashlib.sha256(f"{subject}\0{key}".encode()).hexdigest()
    return f"{_JOB_TYPE}:{digest}"


__all__ = [
    "AnomalyDetectionJobStore",
    "AnomalyDetectionSubmissionError",
    "AnomalyDetectionSubmissionService",
    "parse_detection_period",
]
