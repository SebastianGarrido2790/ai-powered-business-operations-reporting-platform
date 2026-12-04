"""End-to-end RBAC and executive draft-isolation tests for SDD 005."""

import os
import uuid
from collections.abc import Iterator
from typing import cast

import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from support.sourcing_bi_api import (
    auth_headers,
    clean_bi_state,
    configured_sourcing_module,
    seed_analytics_snapshot,
    seed_report_snapshot,
    sourcing_bi_client,
    sourcing_services,
)

from app.modules.sourcing import SourcingModuleContract

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL API integration checks.",
)
pytestmark = requires_database


@pytest.fixture
def bi_client(
    sourcing_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[TestClient, SourcingModuleContract]]:
    clean_bi_state(sourcing_engine)
    module = configured_sourcing_module(monkeypatch)
    seed_analytics_snapshot(sourcing_engine, module)
    with sourcing_bi_client(sourcing_engine, module) as client:
        yield client, module


def _requests() -> list[tuple[str, str, dict[str, object] | None]]:
    report_id = uuid.uuid4()
    return [
        ("GET", "/api/v1/sourcing/kpis?limit=1", None),
        ("GET", "/api/v1/sourcing/kpis/suppliers?limit=1", None),
        ("GET", "/api/v1/sourcing/analytics/freshness", None),
        (
            "POST",
            "/api/v1/sourcing/analytics/refresh",
            {"idempotency_key": "security-refresh"},
        ),
        (
            "POST",
            "/api/v1/sourcing/reports",
            {
                "report_type": "on_demand",
                "period_start": "2026-01-01",
                "period_end": "2026-01-15",
                "idempotency_key": "security-report",
            },
        ),
        ("GET", "/api/v1/sourcing/reports", None),
        ("GET", f"/api/v1/sourcing/reports/{report_id}", None),
        ("GET", f"/api/v1/sourcing/reports/{report_id}/export", None),
        (
            "POST",
            f"/api/v1/sourcing/reports/{report_id}/validate",
            {"target_status": "PUBLISHED"},
        ),
    ]


def _request(
    client: TestClient,
    method: str,
    path: str,
    headers: dict[str, str] | None,
    body: dict[str, object] | None,
) -> Response:
    if method == "GET":
        return cast(Response, client.get(path, headers=headers))
    return cast(Response, client.post(path, json=body, headers=headers))


def test_all_nine_routes_reject_unauthenticated_and_unassigned_callers(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, _module = bi_client
    unassigned = auth_headers("unassigned_role")

    for method, path, body in _requests():
        assert _request(client, method, path, None, body).status_code == 401, path
        assert _request(client, method, path, unassigned, body).status_code == 403, path


def test_executive_viewer_is_read_only_and_cannot_submit_or_validate(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, _module = bi_client
    executive = auth_headers("executive_viewer")
    requests = _requests()

    for method, path, body in requests[:3]:
        assert _request(client, method, path, executive, body).status_code == 200
    assert client.get("/api/v1/sourcing/reports", headers=executive).status_code == 200

    for method, path, body in requests[3:5]:
        assert _request(client, method, path, executive, body).status_code == 403
    assert _request(client, "POST", requests[8][1], executive, requests[8][2]).status_code == 403


def test_report_permission_roles_can_submit_but_only_manager_can_validate(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, _module = bi_client

    for role in ("platform_admin", "operations_analyst", "integration_service"):
        response = client.post(
            "/api/v1/sourcing/reports",
            json={
                "report_type": "on_demand",
                "period_start": "2026-01-01",
                "period_end": "2026-01-15",
                "idempotency_key": f"role-{role}",
            },
            headers=auth_headers(role),
        )
        assert response.status_code == 201, (role, response.text)
        assert (
            client.post(
                f"/api/v1/sourcing/reports/{uuid.uuid4()}/validate",
                json={"target_status": "PUBLISHED"},
                headers=auth_headers(role),
            ).status_code
            == 403
        )


def test_draft_detail_and_export_are_masked_for_executive_viewer(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, module = bi_client
    submission = client.post(
        "/api/v1/sourcing/reports",
        json={
            "report_type": "monthly_executive_summary",
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
            "idempotency_key": "draft-mask",
        },
        headers=auth_headers("operations_analyst"),
    )
    assert submission.status_code == 201
    seed_report_snapshot(
        sourcing_services(client).engine,
        module,
        uuid.UUID(submission.json()["job_id"]),
    )

    report_id = submission.json()["report_id"]
    executive = auth_headers("executive_viewer")
    assert client.get(f"/api/v1/sourcing/reports/{report_id}", headers=executive).status_code == 404
    assert (
        client.get(
            f"/api/v1/sourcing/reports/{report_id}/export",
            headers=executive,
        ).status_code
        == 404
    )
    assert all(
        item["report_id"] != report_id
        for item in client.get("/api/v1/sourcing/reports", headers=executive).json()["items"]
    )


def test_role_matrix_covers_all_nine_route_operations(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, module = bi_client
    engine = sourcing_services(client).engine
    published = client.post(
        "/api/v1/sourcing/reports",
        json={
            "report_type": "daily_operational_digest",
            "period_start": "2026-01-14",
            "period_end": "2026-01-14",
            "idempotency_key": "matrix-published",
        },
        headers=auth_headers("operations_analyst"),
    )
    draft = client.post(
        "/api/v1/sourcing/reports",
        json={
            "report_type": "monthly_executive_summary",
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
            "idempotency_key": "matrix-draft",
        },
        headers=auth_headers("operations_analyst"),
    )
    assert published.status_code == draft.status_code == 201
    seed_report_snapshot(engine, module, uuid.UUID(published.json()["job_id"]))
    seed_report_snapshot(engine, module, uuid.UUID(draft.json()["job_id"]))

    roles = (
        "executive_viewer",
        "platform_admin",
        "operations_analyst",
        "integration_service",
        "operations_manager",
    )
    for role in roles:
        headers = auth_headers(role, subject=f"matrix-{role}")
        assert client.get("/api/v1/sourcing/kpis?limit=1", headers=headers).status_code == 200
        assert (
            client.get("/api/v1/sourcing/kpis/suppliers?limit=1", headers=headers).status_code
            == 200
        )
        assert (
            client.get("/api/v1/sourcing/analytics/freshness", headers=headers).status_code == 200
        )
        listing = client.get("/api/v1/sourcing/reports", headers=headers)
        assert listing.status_code == 200
        assert (
            client.get(
                f"/api/v1/sourcing/reports/{published.json()['report_id']}",
                headers=headers,
            ).status_code
            == 200
        )
        assert (
            client.get(
                f"/api/v1/sourcing/reports/{published.json()['report_id']}/export",
                headers=headers,
            ).status_code
            == 200
        )
        draft_status = client.get(
            f"/api/v1/sourcing/reports/{draft.json()['report_id']}",
            headers=headers,
        ).status_code
        assert draft_status == (404 if role == "executive_viewer" else 200)
        if role == "executive_viewer":
            assert all(
                item["report_id"] != draft.json()["report_id"] for item in listing.json()["items"]
            )

        refresh = client.post(
            "/api/v1/sourcing/analytics/refresh",
            json={"idempotency_key": f"matrix-refresh-{role}"},
            headers=headers,
        )
        report_submit = client.post(
            "/api/v1/sourcing/reports",
            json={
                "report_type": "on_demand",
                "period_start": "2026-01-01",
                "period_end": "2026-01-15",
                "idempotency_key": f"matrix-report-{role}",
            },
            headers=headers,
        )
        if role == "executive_viewer":
            assert refresh.status_code == 403
            assert report_submit.status_code == 403
        else:
            assert refresh.status_code == 201
            assert report_submit.status_code == 201

        validation = client.post(
            f"/api/v1/sourcing/reports/{draft.json()['report_id']}/validate",
            json={"target_status": "PUBLISHED"},
            headers=headers,
        )
        assert validation.status_code == (200 if role == "operations_manager" else 403)
