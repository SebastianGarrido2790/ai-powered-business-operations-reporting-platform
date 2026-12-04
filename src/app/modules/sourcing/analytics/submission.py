"""Idempotent submission of asynchronous analytics refresh jobs."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from app.core.persistence.job_store import JobRecord

_JOB_TYPE = "sourcing.analytics_refresh"


class AnalyticsRefreshJobStore(Protocol):
    def create_job(
        self,
        job_type: str,
        payload: dict[str, object],
        *,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> JobRecord: ...

    def get_job_by_idempotency_key(self, key: str) -> JobRecord | None: ...


class AnalyticsRefreshSubmissionError(ValueError):
    """Invalid analytics refresh submission input."""


class AnalyticsRefreshSubmissionService:
    """Create one refresh job per caller and client idempotency key."""

    def __init__(
        self,
        job_store: AnalyticsRefreshJobStore,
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
        data_cutoff_at: datetime | None = None,
        correlation_id: str | None = None,
    ) -> tuple[JobRecord, bool]:
        actor = _required_text(submitted_by, "submitted_by", 255)
        key = _required_text(idempotency_key, "idempotency_key", 255)
        correlation = (
            None
            if correlation_id is None
            else _required_text(correlation_id, "correlation_id", 100)
        )
        if data_cutoff_at is not None and (
            data_cutoff_at.tzinfo is None or data_cutoff_at.utcoffset() is None
        ):
            raise AnalyticsRefreshSubmissionError("data_cutoff_at must include a timezone.")

        namespaced_key = _namespaced_key(actor, key)
        existing = self._job_store.get_job_by_idempotency_key(namespaced_key)
        if existing is not None:
            if existing.job_type != _JOB_TYPE:
                raise AnalyticsRefreshSubmissionError("Idempotency key belongs to another job.")
            return existing, False

        nonce = str(self._nonce_factory())
        payload: dict[str, object] = {
            "submitted_by": actor,
            "_submission_nonce": nonce,
        }
        if data_cutoff_at is not None:
            payload["data_cutoff_at"] = data_cutoff_at.isoformat()
        job = self._job_store.create_job(
            _JOB_TYPE,
            payload,
            idempotency_key=namespaced_key,
            correlation_id=correlation,
        )
        if job.job_type != _JOB_TYPE:
            raise AnalyticsRefreshSubmissionError("Idempotency key belongs to another job.")
        return job, job.payload.get("_submission_nonce") == nonce


def _required_text(value: str, field: str, max_length: int) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise AnalyticsRefreshSubmissionError(f"{field} must not be blank.")
    if len(cleaned) > max_length:
        raise AnalyticsRefreshSubmissionError(f"{field} exceeds the maximum length.")
    return cleaned


def _namespaced_key(subject: str, key: str) -> str:
    digest = hashlib.sha256(f"{subject}\0{key}".encode()).hexdigest()
    return f"{_JOB_TYPE}:{digest}"


__all__ = ["AnalyticsRefreshSubmissionError", "AnalyticsRefreshSubmissionService"]
