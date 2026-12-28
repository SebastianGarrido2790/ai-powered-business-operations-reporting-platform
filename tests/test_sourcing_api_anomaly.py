"""PostgreSQL API contract tests for anomaly detection and signal routes."""

from __future__ import annotations

import hashlib
import os
import uuid
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from support import analytics_cases
from support.sourcing_bi_api import (
    auth_headers,
    configured_sourcing_module,
    sourcing_bi_client,
)

from app.core.persistence.job_store import JobStore
from app.modules.sourcing.anomaly_runtime.store import PostgresAnomalyStore, SignalRow

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL API integration checks.",
)
pytestmark = requires_database

SUPPLIER_ONE = uuid.UUID("11111111-1111-4111-8111-111111111111")
SUPPLIER_TWO = uuid.UUID("22222222-2222-4222-8222-222222222222")
ENTITY_ONE = uuid.UUID("00000000-0000-4000-8000-000000000001")
ENTITY_TWO = uuid.UUID("00000000-0000-4000-8000-000000000002")
ENTITY_THREE = uuid.UUID("00000000-0000-4000-8000-000000000003")
ENTITY_FOUR = uuid.UUID("00000000-0000-4000-8000-000000000004")
ENTITY_FIVE = uuid.UUID("00000000-0000-4000-8000-000000000005")
ENTITY_SIX = uuid.UUID("00000000-0000-4000-8000-000000000006")
FEB = date(2026, 2, 1)
JAN = date(2026, 1, 1)
VERSION = "1.0.0+1.0.0+fd5909d02ee7"


def _namespaced_key(actor: str, key: str) -> str:
    digest = hashlib.sha256(f"{actor}\0{key}".encode()).hexdigest()
    return f"sourcing.anomaly_detection:{digest}"


def _clean_anomaly_state(engine: Engine) -> None:
    analytics_tables = ", ".join(
        f"analytics_sourcing.{table}" for table in analytics_cases.ANALYTICS_TABLES
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM platform.idempotency_keys WHERE job_id IN "
                "(SELECT id FROM platform.jobs WHERE job_type IN "
                "('sourcing.analytics_refresh', 'sourcing.report_generation', "
                "'sourcing.anomaly_detection'))"
            )
        )
        connection.execute(
            text(
                "DELETE FROM platform.jobs WHERE job_type IN "
                "('sourcing.analytics_refresh', 'sourcing.report_generation', "
                "'sourcing.anomaly_detection')"
            )
        )
        connection.execute(
            text(
                "TRUNCATE TABLE sourcing.anomaly_signals, "
                "analytics_sourcing.report_narratives, analytics_sourcing.report_runs, "
                f"{analytics_tables}"
            )
        )


@pytest.fixture
def anomaly_client(
    sourcing_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, Engine]]:
    _clean_anomaly_state(sourcing_engine)
    module = configured_sourcing_module(monkeypatch)
    try:
        with sourcing_bi_client(sourcing_engine, module) as client:
            yield client, sourcing_engine
    finally:
        _clean_anomaly_state(sourcing_engine)


def _row(
    *,
    entity_id: uuid.UUID,
    supplier_id: uuid.UUID,
    detection_period: date,
    use_case: str,
    entity_type: str,
    classification: str,
    severity: str,
    detection_method: str = "deterministic",
    deviation_value: Decimal | None = Decimal("1.2000"),
    baseline_value: Decimal | None = Decimal("0.5000"),
    baseline_basis: str | None = "supplier",
    evidence: dict[str, Any] | None = None,
) -> SignalRow:
    return SignalRow(
        use_case=use_case,
        entity_type=entity_type,
        entity_id=entity_id,
        supplier_id=supplier_id,
        detection_period=detection_period,
        classification=classification,
        severity=severity,
        deviation_value=deviation_value,
        baseline_value=baseline_value,
        baseline_basis=baseline_basis,
        detection_method=detection_method,
        detection_version=VERSION,
        evidence=dict(evidence or {"origin_source_id": "erp_master_data", "job_id": "seed-job"}),
    )


def _seed_rows(engine: Engine) -> None:
    rows = [
        _row(
            entity_id=ENTITY_ONE,
            supplier_id=SUPPLIER_ONE,
            detection_period=FEB,
            use_case="price_deviation",
            entity_type="purchase_order",
            classification="ANOMALY",
            severity="HIGH",
        ),
        _row(
            entity_id=ENTITY_TWO,
            supplier_id=SUPPLIER_ONE,
            detection_period=FEB,
            use_case="price_deviation",
            entity_type="purchase_order",
            classification="NORMAL",
            severity="NONE",
            deviation_value=Decimal("0.1000"),
            baseline_value=Decimal("0.0950"),
        ),
        _row(
            entity_id=ENTITY_THREE,
            supplier_id=SUPPLIER_TWO,
            detection_period=FEB,
            use_case="lead_time",
            entity_type="delivery",
            classification="NORMAL",
            severity="NONE",
            baseline_basis="category",
        ),
        _row(
            entity_id=ENTITY_FOUR,
            supplier_id=SUPPLIER_ONE,
            detection_period=FEB,
            use_case="response_time",
            entity_type="quote",
            classification="INSUFFICIENT_DATA",
            severity="NONE",
            deviation_value=None,
            baseline_value=None,
            baseline_basis=None,
        ),
        _row(
            entity_id=ENTITY_FIVE,
            supplier_id=SUPPLIER_TWO,
            detection_period=JAN,
            use_case="price_deviation",
            entity_type="purchase_order",
            classification="NORMAL",
            severity="NONE",
        ),
        _row(
            entity_id=ENTITY_SIX,
            supplier_id=SUPPLIER_ONE,
            detection_period=JAN,
            use_case="lead_time",
            entity_type="delivery",
            classification="ANOMALY",
            severity="MEDIUM",
            detection_method="alternate",
            deviation_value=Decimal("3.5000"),
        ),
    ]
    store = PostgresAnomalyStore(engine)
    for key in sorted({(row.detection_period, row.detection_method) for row in rows}):
        store.replace_snapshot(
            detection_period=key[0],
            detection_method=key[1],
            rows=[row for row in rows if (row.detection_period, row.detection_method) == key],
        )


def test_signal_read_route_requires_auth_and_sourcing_read(
    anomaly_client: tuple[TestClient, Engine],
) -> None:
    client, _ = anomaly_client

    assert client.get("/api/v1/sourcing/anomaly-signals").status_code == 401
    assert (
        client.get(
            "/api/v1/sourcing/anomaly-signals",
            headers=auth_headers("unassigned_role"),
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/v1/sourcing/anomaly-signals",
            headers=auth_headers("executive_viewer"),
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/v1/sourcing/anomaly-signals",
            headers=auth_headers("operations_analyst"),
        ).status_code
        == 200
    )


def test_submission_route_requires_auth_and_sourcing_report(
    anomaly_client: tuple[TestClient, Engine],
) -> None:
    client, engine = anomaly_client
    body = {"idempotency_key": "permission-key", "detection_period": "2026-01"}

    assert client.post("/api/v1/sourcing/anomaly-detections", json=body).status_code == 401
    assert (
        client.post(
            "/api/v1/sourcing/anomaly-detections",
            json=body,
            headers=auth_headers("executive_viewer"),
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/sourcing/anomaly-detections",
            json=body,
            headers=auth_headers("unassigned_role"),
        ).status_code
        == 403
    )
    with engine.connect() as connection:
        count = connection.execute(
            text("SELECT count(*) FROM platform.jobs WHERE job_type = 'sourcing.anomaly_detection'")
        ).scalar_one()
    assert count == 0


def test_submission_returns_201_and_200_replay_with_location_and_fields(
    anomaly_client: tuple[TestClient, Engine],
) -> None:
    client, engine = anomaly_client
    headers = {
        **auth_headers("operations_analyst", subject="analyst-1"),
        "X-Correlation-ID": "corr-api-1",
    }
    payload = {"idempotency_key": "api-key-1", "detection_period": "2026-01"}

    first = client.post("/api/v1/sourcing/anomaly-detections", json=payload, headers=headers)
    replay = client.post(
        "/api/v1/sourcing/anomaly-detections",
        json={"idempotency_key": "api-key-1", "detection_period": "2026-02"},
        headers=headers,
    )

    assert first.status_code == 201
    assert first.headers["Location"] == (
        "/api/v1/sourcing/anomaly-signals?period_from=2026-01-01&period_to=2026-01-01"
    )
    first_body = first.json()
    assert set(first_body) == {
        "job_id",
        "job_status",
        "created",
        "detection_period",
        "correlation_id",
    }
    assert first_body["job_status"] == "QUEUED"
    assert first_body["created"] is True
    assert first_body["detection_period"] == "2026-01-01"
    assert first_body["correlation_id"] == "corr-api-1"

    assert replay.status_code == 200
    assert replay.headers["Location"] == first.headers["Location"]
    replay_body = replay.json()
    assert replay_body["job_id"] == first_body["job_id"]
    assert replay_body["created"] is False
    assert replay_body["job_status"] == "QUEUED"
    assert replay_body["detection_period"] == "2026-01-01"
    assert replay_body["correlation_id"] == "corr-api-1"

    job = JobStore(engine).get_job_by_id(uuid.UUID(first_body["job_id"]))
    assert job is not None
    assert job.job_type == "sourcing.anomaly_detection"
    assert job.status == "QUEUED"
    assert job.idempotency_key == _namespaced_key("analyst-1", "api-key-1")
    assert job.payload["submitted_by"] == "analyst-1"
    assert job.payload["detection_period"] == "2026-01-01"
    assert isinstance(job.payload["_submission_nonce"], str)

    with engine.connect() as connection:
        jobs = connection.execute(
            text("SELECT count(*) FROM platform.jobs WHERE job_type = 'sourcing.anomaly_detection'")
        ).scalar_one()
        signals = connection.execute(
            text("SELECT count(*) FROM sourcing.anomaly_signals")
        ).scalar_one()
    assert jobs == 1
    assert signals == 0


def test_submission_rejects_foreign_job_type_key_with_sanitized_422(
    anomaly_client: tuple[TestClient, Engine],
) -> None:
    client, engine = anomaly_client
    key = _namespaced_key("analyst-1", "conflict-key")
    foreign = JobStore(engine).create_job(
        "sourcing.analytics_refresh",
        {"submitted_by": "analyst-1"},
        idempotency_key=key,
    )

    response = client.post(
        "/api/v1/sourcing/anomaly-detections",
        json={"idempotency_key": "conflict-key", "detection_period": "2026-01"},
        headers=auth_headers("operations_analyst", subject="analyst-1"),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_anomaly_submission"
    assert "conflict-key" not in response.text
    assert str(foreign.id) not in response.text
    assert "sourcing.analytics_refresh" not in response.text
    unchanged = JobStore(engine).get_job_by_idempotency_key(key)
    assert unchanged == foreign


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"detection_period": "2026-01"},
        {"idempotency_key": "key"},
        {"idempotency_key": "   ", "detection_period": "2026-01"},
        {"idempotency_key": "k" * 256, "detection_period": "2026-01"},
        {"idempotency_key": 123, "detection_period": "2026-01"},
        {"idempotency_key": "key", "detection_period": "2026-13"},
        {"idempotency_key": "key", "detection_period": "2026-00"},
        {"idempotency_key": "key", "detection_period": "2026-1"},
        {"idempotency_key": "key", "detection_period": "2026-01-01"},
        {"idempotency_key": "key", "detection_period": "not-a-month"},
        {
            "idempotency_key": "key",
            "detection_period": "2026-01",
            "unexpected": "field",
        },
    ],
)
def test_submission_validation_errors_are_sanitized_422(
    anomaly_client: tuple[TestClient, Engine],
    body: dict[str, Any],
) -> None:
    client, engine = anomaly_client

    response = client.post(
        "/api/v1/sourcing/anomaly-detections",
        json=body,
        headers=auth_headers("operations_analyst"),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_anomaly_submission"
    with engine.connect() as connection:
        count = connection.execute(
            text("SELECT count(*) FROM platform.jobs WHERE job_type = 'sourcing.anomaly_detection'")
        ).scalar_one()
    assert count == 0


@pytest.mark.parametrize("raw_body", ["null", "[]", '"string"', "not-json"])
def test_submission_rejects_non_object_bodies(
    anomaly_client: tuple[TestClient, Engine],
    raw_body: str,
) -> None:
    client, _ = anomaly_client

    response = client.post(
        "/api/v1/sourcing/anomaly-detections",
        content=raw_body,
        headers={
            **auth_headers("operations_analyst"),
            "Content-Type": "application/json",
        },
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_anomaly_submission"


def test_signal_read_returns_complete_fields_and_deterministic_order(
    anomaly_client: tuple[TestClient, Engine],
) -> None:
    client, engine = anomaly_client
    _seed_rows(engine)

    response = client.get(
        "/api/v1/sourcing/anomaly-signals",
        headers=auth_headers("executive_viewer"),
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["limit"] == 50
    assert payload["offset"] == 0
    assert payload["has_more"] is False
    assert "total" not in payload
    items = payload["items"]
    assert [item["entity_id"] for item in items] == [
        str(ENTITY_THREE),
        str(ENTITY_ONE),
        str(ENTITY_TWO),
        str(ENTITY_FOUR),
        str(ENTITY_SIX),
        str(ENTITY_FIVE),
    ]
    assert {item["classification"] for item in items} == {
        "ANOMALY",
        "NORMAL",
        "INSUFFICIENT_DATA",
    }
    expected_fields = {
        "signal_id",
        "use_case",
        "entity_type",
        "entity_id",
        "supplier_id",
        "detection_period",
        "detected_at",
        "classification",
        "severity",
        "deviation_value",
        "baseline_value",
        "baseline_basis",
        "detection_method",
        "detection_version",
        "evidence",
        "suppressed",
    }
    for item in items:
        assert set(item) == expected_fields
        assert item["suppressed"] is False
        assert isinstance(item["evidence"], dict)
        assert item["detection_version"] == VERSION
        datetime.fromisoformat(item["detected_at"])

    first = items[1]
    assert first["entity_id"] == str(ENTITY_ONE)
    assert first["use_case"] == "price_deviation"
    assert first["entity_type"] == "purchase_order"
    assert first["supplier_id"] == str(SUPPLIER_ONE)
    assert first["detection_period"] == "2026-02-01"
    assert first["classification"] == "ANOMALY"
    assert first["severity"] == "HIGH"
    assert first["deviation_value"] == "1.2000"
    assert first["baseline_value"] == "0.5000"
    assert first["baseline_basis"] == "supplier"
    assert first["detection_method"] == "deterministic"
    assert first["evidence"] == {
        "origin_source_id": "erp_master_data",
        "job_id": "seed-job",
    }

    insufficient = next(item for item in items if item["entity_id"] == str(ENTITY_FOUR))
    assert insufficient["classification"] == "INSUFFICIENT_DATA"
    assert insufficient["deviation_value"] is None
    assert insufficient["baseline_value"] is None
    assert insufficient["baseline_basis"] is None


@pytest.mark.parametrize(
    ("params", "expected_entities"),
    [
        ({"use_case": "price_deviation"}, {ENTITY_ONE, ENTITY_TWO, ENTITY_FIVE}),
        ({"use_case": "lead_time"}, {ENTITY_THREE, ENTITY_SIX}),
        ({"use_case": "response_time"}, {ENTITY_FOUR}),
        ({"supplier_id": str(SUPPLIER_ONE)}, {ENTITY_ONE, ENTITY_TWO, ENTITY_FOUR, ENTITY_SIX}),
        ({"supplier_id": str(SUPPLIER_TWO)}, {ENTITY_THREE, ENTITY_FIVE}),
        ({"severity": "HIGH"}, {ENTITY_ONE}),
        ({"severity": "MEDIUM"}, {ENTITY_SIX}),
        ({"severity": "NONE"}, {ENTITY_TWO, ENTITY_THREE, ENTITY_FOUR, ENTITY_FIVE}),
        ({"classification": "ANOMALY"}, {ENTITY_ONE, ENTITY_SIX}),
        ({"classification": "NORMAL"}, {ENTITY_TWO, ENTITY_THREE, ENTITY_FIVE}),
        ({"classification": "INSUFFICIENT_DATA"}, {ENTITY_FOUR}),
        ({"period_from": "2026-02-01"}, {ENTITY_ONE, ENTITY_TWO, ENTITY_THREE, ENTITY_FOUR}),
        ({"period_to": "2026-01-01"}, {ENTITY_FIVE, ENTITY_SIX}),
        (
            {"period_from": "2026-01-01", "period_to": "2026-02-01"},
            {ENTITY_ONE, ENTITY_TWO, ENTITY_THREE, ENTITY_FOUR, ENTITY_FIVE, ENTITY_SIX},
        ),
        (
            {
                "use_case": "price_deviation",
                "supplier_id": str(SUPPLIER_ONE),
                "severity": "HIGH",
                "classification": "ANOMALY",
                "period_from": "2026-02-01",
                "period_to": "2026-02-01",
            },
            {ENTITY_ONE},
        ),
        ({"supplier_id": str(uuid.uuid4())}, set()),
    ],
)
def test_signal_filters_select_the_expected_rows(
    anomaly_client: tuple[TestClient, Engine],
    params: dict[str, str],
    expected_entities: set[uuid.UUID],
) -> None:
    client, engine = anomaly_client
    _seed_rows(engine)

    response = client.get(
        "/api/v1/sourcing/anomaly-signals",
        params=params,
        headers=auth_headers("operations_analyst"),
    )

    assert response.status_code == 200
    payload = response.json()
    assert {uuid.UUID(item["entity_id"]) for item in payload["items"]} == expected_entities
    assert payload["has_more"] is False


def test_signal_read_omits_classification_filter_by_default(
    anomaly_client: tuple[TestClient, Engine],
) -> None:
    client, engine = anomaly_client
    _seed_rows(engine)

    response = client.get(
        "/api/v1/sourcing/anomaly-signals",
        headers=auth_headers("operations_analyst"),
    )

    assert response.status_code == 200
    assert {item["classification"] for item in response.json()["items"]} == {
        "ANOMALY",
        "NORMAL",
        "INSUFFICIENT_DATA",
    }


def test_signal_read_paginates_with_limit_offset_and_has_more(
    anomaly_client: tuple[TestClient, Engine],
) -> None:
    client, engine = anomaly_client
    _seed_rows(engine)
    expected = [
        str(ENTITY_THREE),
        str(ENTITY_ONE),
        str(ENTITY_TWO),
        str(ENTITY_FOUR),
        str(ENTITY_SIX),
        str(ENTITY_FIVE),
    ]

    first = client.get(
        "/api/v1/sourcing/anomaly-signals",
        params={"limit": 2, "offset": 0},
        headers=auth_headers("operations_analyst"),
    ).json()
    middle = client.get(
        "/api/v1/sourcing/anomaly-signals",
        params={"limit": 2, "offset": 2},
        headers=auth_headers("operations_analyst"),
    ).json()
    last = client.get(
        "/api/v1/sourcing/anomaly-signals",
        params={"limit": 2, "offset": 4},
        headers=auth_headers("operations_analyst"),
    ).json()
    max_page = client.get(
        "/api/v1/sourcing/anomaly-signals",
        params={"limit": 200, "offset": 0},
        headers=auth_headers("operations_analyst"),
    ).json()

    assert [item["entity_id"] for item in first["items"]] == expected[:2]
    assert first["limit"] == 2
    assert first["offset"] == 0
    assert first["has_more"] is True
    assert [item["entity_id"] for item in middle["items"]] == expected[2:4]
    assert middle["has_more"] is True
    assert [item["entity_id"] for item in last["items"]] == expected[4:]
    assert last["has_more"] is False
    assert [item["entity_id"] for item in max_page["items"]] == expected
    assert max_page["limit"] == 200
    assert max_page["has_more"] is False


@pytest.mark.parametrize(
    "params",
    [
        {"use_case": "other"},
        {"severity": "CRITICAL"},
        {"classification": "MAYBE"},
        {"supplier_id": "not-a-uuid"},
        {"period_from": "2026-02-02"},
        {"period_from": "2026-13-01"},
        {"period_to": "2026-01-01 00:00:00"},
        {"period_from": "2026-02-01", "period_to": "2026-01-01"},
        {"limit": "0"},
        {"limit": "201"},
        {"limit": "abc"},
        {"limit": ""},
        {"offset": "-1"},
        {"offset": "abc"},
    ],
)
def test_invalid_signal_query_parameters_return_sanitized_422(
    anomaly_client: tuple[TestClient, Engine],
    params: dict[str, str],
) -> None:
    client, engine = anomaly_client
    _seed_rows(engine)

    response = client.get(
        "/api/v1/sourcing/anomaly-signals",
        params=params,
        headers=auth_headers("executive_viewer"),
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_anomaly_query"
    assert response.headers["X-Correlation-ID"] == response.json()["correlation_id"]


def test_empty_signal_read_returns_an_empty_page(
    anomaly_client: tuple[TestClient, Engine],
) -> None:
    client, _ = anomaly_client

    response = client.get(
        "/api/v1/sourcing/anomaly-signals",
        headers=auth_headers("operations_analyst"),
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "limit": 50,
        "offset": 0,
        "has_more": False,
    }
