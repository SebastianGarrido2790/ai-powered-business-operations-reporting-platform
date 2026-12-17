"""Unit tests for idempotent anomaly detection job submission (SDD 003)."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from app.core.persistence.job_store import InMemoryJobStore, JobRecord
from app.modules.sourcing.anomaly_runtime.submission import (
    AnomalyDetectionSubmissionError,
    AnomalyDetectionSubmissionService,
    parse_detection_period,
)

NONCE = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")


def _namespaced_key(actor: str, key: str) -> str:
    digest = hashlib.sha256(f"{actor}\0{key}".encode()).hexdigest()
    return f"sourcing.anomaly_detection:{digest}"


def _record(
    *,
    job_type: str = "sourcing.anomaly_detection",
    payload: dict[str, Any] | None = None,
    idempotency_key: str | None = None,
) -> JobRecord:
    now = datetime.now(UTC)
    return JobRecord(
        id=uuid.uuid4(),
        job_type=job_type,
        status="QUEUED",
        payload=payload or {},
        correlation_id=None,
        idempotency_key=idempotency_key,
        attempt_count=0,
        max_attempts=3,
        claim_lease_until=None,
        scheduled_at=now,
        created_at=now,
        updated_at=now,
    )


class _ForeignReturnStore:
    def __init__(self, job: JobRecord) -> None:
        self.job = job
        self.create_calls = 0

    def create_job(
        self,
        job_type: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
    ) -> JobRecord:
        self.create_calls += 1
        return self.job

    def get_job_by_idempotency_key(self, key: str) -> JobRecord | None:
        return None


def test_parse_detection_period_returns_first_day_of_month() -> None:
    assert parse_detection_period("2026-01") == date(2026, 1, 1)
    assert parse_detection_period("2026-12") == date(2026, 12, 1)
    assert parse_detection_period("2024-02") == date(2024, 2, 1)


@pytest.mark.parametrize(
    "value",
    [
        "",
        "2026-1",
        "2026-00",
        "2026-13",
        "2026-01-01",
        "2026/01",
        "202601",
        " 2026-01",
        "2026-01 ",
        "abcd-01",
        "2026-1a",
    ],
)
def test_parse_detection_period_rejects_invalid_months(value: str) -> None:
    with pytest.raises(AnomalyDetectionSubmissionError):
        parse_detection_period(value)


def test_submit_creates_one_queued_job_with_namespaced_key_and_payload() -> None:
    store = InMemoryJobStore()
    service = AnomalyDetectionSubmissionService(store, nonce_factory=lambda: NONCE)

    job, created = service.submit(
        submitted_by="  analyst-1  ",
        idempotency_key="  client-key  ",
        detection_period="2026-01",
        correlation_id="  corr-1  ",
    )

    expected_key = _namespaced_key("analyst-1", "client-key")
    assert created is True
    assert job.job_type == "sourcing.anomaly_detection"
    assert job.status == "QUEUED"
    assert job.idempotency_key == expected_key
    assert job.correlation_id == "corr-1"
    assert job.payload == {
        "submitted_by": "analyst-1",
        "detection_period": "2026-01-01",
        "_submission_nonce": str(NONCE),
    }
    assert store.get_job_by_idempotency_key(expected_key) == job


def test_replay_returns_existing_job_without_creating_another() -> None:
    store = InMemoryJobStore()
    nonces = iter(
        [
            uuid.UUID("11111111-1111-4111-8111-111111111111"),
            uuid.UUID("22222222-2222-4222-8222-222222222222"),
        ]
    )
    service = AnomalyDetectionSubmissionService(store, nonce_factory=lambda: next(nonces))

    first, created_first = service.submit(
        submitted_by="analyst-1",
        idempotency_key="same-key",
        detection_period="2026-01",
        correlation_id="corr-1",
    )
    replay, created_replay = service.submit(
        submitted_by="analyst-1",
        idempotency_key="same-key",
        detection_period="2026-02",
        correlation_id="corr-2",
    )

    assert created_first is True
    assert created_replay is False
    assert replay == first
    assert replay.payload["detection_period"] == "2026-01-01"
    assert replay.correlation_id == "corr-1"
    assert list(nonces) == [uuid.UUID("22222222-2222-4222-8222-222222222222")]


def test_actor_scoping_separates_same_client_key() -> None:
    store = InMemoryJobStore()
    service = AnomalyDetectionSubmissionService(store, nonce_factory=lambda: NONCE)

    first, created_first = service.submit(
        submitted_by="analyst-1",
        idempotency_key="shared-key",
        detection_period="2026-01",
    )
    second, created_second = service.submit(
        submitted_by="analyst-2",
        idempotency_key="shared-key",
        detection_period="2026-01",
    )

    assert created_first is True
    assert created_second is True
    assert first.id != second.id
    assert first.idempotency_key == _namespaced_key("analyst-1", "shared-key")
    assert second.idempotency_key == _namespaced_key("analyst-2", "shared-key")
    assert first.payload["submitted_by"] == "analyst-1"
    assert second.payload["submitted_by"] == "analyst-2"


def test_foreign_job_type_owns_namespaced_key() -> None:
    store = InMemoryJobStore()
    key = _namespaced_key("analyst-1", "conflict-key")
    foreign = store.create_job(
        "sourcing.analytics_refresh",
        {"submitted_by": "analyst-1", "data_cutoff_at": "2026-01-31T00:00:00+00:00"},
        idempotency_key=key,
    )
    service = AnomalyDetectionSubmissionService(store, nonce_factory=lambda: NONCE)

    with pytest.raises(AnomalyDetectionSubmissionError, match="another job"):
        service.submit(
            submitted_by="analyst-1",
            idempotency_key="conflict-key",
            detection_period="2026-01",
        )

    unchanged = store.get_job_by_idempotency_key(key)
    assert unchanged == foreign
    assert unchanged is not None
    assert unchanged.job_type == "sourcing.analytics_refresh"


def test_store_returning_foreign_job_is_rejected() -> None:
    foreign = _record(
        job_type="sourcing.analytics_refresh",
        payload={"submitted_by": "analyst-1"},
    )
    store = _ForeignReturnStore(foreign)
    service = AnomalyDetectionSubmissionService(store, nonce_factory=lambda: NONCE)

    with pytest.raises(AnomalyDetectionSubmissionError, match="another job"):
        service.submit(
            submitted_by="analyst-1",
            idempotency_key="race-key",
            detection_period="2026-01",
        )
    assert store.create_calls == 1


def test_store_returning_existing_anomaly_job_reports_replay() -> None:
    existing = _record(
        job_type="sourcing.anomaly_detection",
        payload={
            "submitted_by": "analyst-1",
            "detection_period": "2026-01-01",
            "_submission_nonce": "older-nonce",
        },
    )
    store = _ForeignReturnStore(existing)
    service = AnomalyDetectionSubmissionService(store, nonce_factory=lambda: NONCE)

    job, created = service.submit(
        submitted_by="analyst-1",
        idempotency_key="race-key",
        detection_period="2026-01",
    )

    assert job == existing
    assert created is False
    assert store.create_calls == 1


@pytest.mark.parametrize(
    ("submitted_by", "idempotency_key", "correlation_id"),
    [
        ("", "key", None),
        ("   ", "key", None),
        ("analyst", "", None),
        ("analyst", "   ", None),
        ("analyst", "k" * 256, None),
        ("a" * 256, "key", None),
        ("analyst", "key", " "),
        ("analyst", "key", "c" * 101),
    ],
)
def test_blank_or_oversized_submission_fields_are_rejected(
    submitted_by: str,
    idempotency_key: str,
    correlation_id: str | None,
) -> None:
    store = InMemoryJobStore()
    service = AnomalyDetectionSubmissionService(store)

    with pytest.raises(AnomalyDetectionSubmissionError):
        service.submit(
            submitted_by=submitted_by,
            idempotency_key=idempotency_key,
            detection_period="2026-01",
            correlation_id=correlation_id,
        )


def test_invalid_detection_period_is_rejected_before_creating_job() -> None:
    store = InMemoryJobStore()
    service = AnomalyDetectionSubmissionService(store)

    with pytest.raises(AnomalyDetectionSubmissionError):
        service.submit(
            submitted_by="analyst-1",
            idempotency_key="key",
            detection_period="2026-13",
        )

    expected_key = _namespaced_key("analyst-1", "key")
    assert store.get_job_by_idempotency_key(expected_key) is None


def test_submission_payload_has_no_execution_results_or_raw_actor_secret() -> None:
    store = InMemoryJobStore()
    service = AnomalyDetectionSubmissionService(store, nonce_factory=lambda: NONCE)

    job, _ = service.submit(
        submitted_by="analyst-1",
        idempotency_key="secret-client-token",
        detection_period="2026-03",
        correlation_id="corr-9",
    )

    assert set(job.payload) == {"submitted_by", "detection_period", "_submission_nonce"}
    assert job.payload["detection_period"] == "2026-03-01"
    assert job.job_type == "sourcing.anomaly_detection"
    assert job.status == "QUEUED"
    assert job.claim_lease_until is None
    assert job.attempt_count == 0
    assert job.scheduled_at <= datetime.now(UTC) + timedelta(seconds=5)
