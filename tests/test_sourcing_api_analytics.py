"""PostgreSQL API contract tests for Sourcing analytics routes."""

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from support.sourcing_bi_api import (
    auth_headers,
    clean_bi_state,
    configured_sourcing_module,
    seed_analytics_snapshot,
    sourcing_bi_client,
)

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL API integration checks.",
)
pytestmark = requires_database


@pytest.fixture
def bi_client(
    sourcing_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, object]]:
    clean_bi_state(sourcing_engine)
    module = configured_sourcing_module(monkeypatch)
    seed_analytics_snapshot(sourcing_engine, module)
    with sourcing_bi_client(sourcing_engine, module) as client:
        yield client, module


def test_kpi_route_filters_and_paginates(bi_client: tuple[TestClient, object]) -> None:
    client, _ = bi_client
    response = client.get(
        "/api/v1/sourcing/kpis",
        params={"period_kind": "CUMULATIVE", "limit": 1, "offset": 0},
        headers=auth_headers("operations_analyst"),
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["items"]) == 1
    assert payload["total"] > 1
    assert payload["limit"] == 1
    assert payload["items"][0]["kpi_catalog_version"] == "1.0.0"


def test_kpi_route_rejects_unbounded_page_and_unpaired_dates(
    bi_client: tuple[TestClient, object],
) -> None:
    client, _ = bi_client
    oversized = client.get(
        "/api/v1/sourcing/kpis",
        params={"limit": 101},
        headers=auth_headers("operations_analyst"),
    )
    unpaired = client.get(
        "/api/v1/sourcing/kpis",
        params={"period_start": "2026-01-01"},
        headers=auth_headers("operations_analyst"),
    )

    assert oversized.status_code == 422
    assert unpaired.status_code == 422
    assert oversized.json()["code"] == "validation_error"


def test_supplier_scorecards_default_to_cumulative_snapshot(
    bi_client: tuple[TestClient, object],
) -> None:
    client, _ = bi_client
    response = client.get(
        "/api/v1/sourcing/kpis/suppliers",
        params={"supplier_id": "11111111-1111-1111-1111-111111111111", "limit": 5},
        headers=auth_headers("executive_viewer"),
    )

    assert response.status_code == 200
    page = response.json()
    assert page["total"] == 1
    assert page["items"][0]["supplier_id"] == "11111111-1111-1111-1111-111111111111"
    assert page["items"][0]["spend_by_currency"] == {"EUR": "120.0000"}


def test_freshness_route_returns_latest_completed_refresh(
    bi_client: tuple[TestClient, object],
) -> None:
    client, _ = bi_client
    response = client.get(
        "/api/v1/sourcing/analytics/freshness",
        headers=auth_headers("operations_analyst"),
    )

    assert response.status_code == 200
    assert response.json()["kpi_catalog_version"] == "1.0.0"
    assert response.json()["completed_at"] is not None


def test_refresh_submission_is_async_and_caller_idempotent(
    bi_client: tuple[TestClient, object],
) -> None:
    client, _ = bi_client
    payload = {"idempotency_key": "api-refresh-1", "data_cutoff_at": "2026-01-31T23:00:00Z"}
    headers = auth_headers("operations_analyst", subject="analyst-1")

    first = client.post("/api/v1/sourcing/analytics/refresh", json=payload, headers=headers)
    replay_payload = {
        "idempotency_key": payload["idempotency_key"],
        "data_cutoff_at": "2026-02-01T23:00:00Z",
    }
    replay = client.post(
        "/api/v1/sourcing/analytics/refresh",
        json=replay_payload,
        headers=headers,
    )

    assert first.status_code == 201
    assert first.headers["Location"] == "/api/v1/sourcing/analytics/freshness"
    assert replay.status_code == 200
    assert first.json()["created"] is True
    assert replay.json()["created"] is False
    assert replay.json()["job_id"] == first.json()["job_id"]
    assert replay.json()["data_cutoff_at"] == first.json()["data_cutoff_at"]


def test_refresh_submission_forbids_executive_viewer(
    bi_client: tuple[TestClient, object],
) -> None:
    client, _ = bi_client
    response = client.post(
        "/api/v1/sourcing/analytics/refresh",
        json={"idempotency_key": "executive-refresh"},
        headers=auth_headers("executive_viewer"),
    )

    assert response.status_code == 403
