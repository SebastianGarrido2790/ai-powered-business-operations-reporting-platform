"""PostgreSQL API contract tests for report routes and draft isolation."""

import os
import uuid
from collections.abc import Iterator
from datetime import date
from typing import cast

import pytest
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
from app.modules.sourcing.reporting.projections import ReportProjectionService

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


def _submit(
    client: TestClient,
    *,
    report_type: str,
    start: date,
    end: date,
    idempotency_key: str,
    role: str = "operations_analyst",
    subject: str = "analyst-1",
    supplier_id: str | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "report_type": report_type,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "idempotency_key": idempotency_key,
    }
    if supplier_id is not None:
        payload["supplier_id"] = supplier_id
    response = client.post(
        "/api/v1/sourcing/reports",
        json=payload,
        headers=auth_headers(role, subject=subject),
    )
    assert response.status_code in {200, 201}, response.text
    return cast(dict[str, object], response.json())


def test_report_submission_replay_and_supplier_scope(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, _module = bi_client
    payload = {
        "report_type": "on_demand",
        "period_start": "2026-01-01",
        "period_end": "2026-01-15",
        "idempotency_key": "on-demand-api",
        "supplier_id": "11111111-1111-1111-1111-111111111111",
    }
    headers = auth_headers("operations_analyst", subject="analyst-1")

    created = client.post("/api/v1/sourcing/reports", json=payload, headers=headers)
    replay = client.post("/api/v1/sourcing/reports", json=payload, headers=headers)

    assert created.status_code == 201
    assert replay.status_code == 200
    assert created.headers["Location"] == f"/api/v1/sourcing/reports/{created.json()['report_id']}"
    assert created.json()["supplier_id"] == payload["supplier_id"]
    assert created.json()["created"] is True
    assert replay.json()["created"] is False
    assert replay.json()["report_id"] == created.json()["report_id"]


def test_non_on_demand_supplier_scope_returns_422(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, _module = bi_client
    response = client.post(
        "/api/v1/sourcing/reports",
        json={
            "report_type": "daily_operational_digest",
            "period_start": "2026-01-14",
            "period_end": "2026-01-14",
            "supplier_id": "11111111-1111-1111-1111-111111111111",
            "idempotency_key": "wrong-scope",
        },
        headers=auth_headers("operations_analyst"),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"
    assert response.json()["detail"]["code"] == "validation_error"
    assert response.json()["correlation_id"] == response.headers["x-correlation-id"]
    assert all("ctx" not in error and "input" not in error for error in response.json()["details"])


def test_executive_viewer_only_lists_and_exports_published_reports(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, module = bi_client
    api = client
    monthly = _submit(
        api,
        report_type="monthly_executive_summary",
        start=date(2026, 1, 1),
        end=date(2026, 1, 31),
        idempotency_key="monthly-draft",
    )
    daily = _submit(
        api,
        report_type="daily_operational_digest",
        start=date(2026, 1, 14),
        end=date(2026, 1, 14),
        idempotency_key="daily-published",
    )
    # The API submission returns stable identifiers; the worker writes snapshots.
    engine = sourcing_services(client).engine
    seed_report_snapshot(engine, module, uuid.UUID(str(monthly["job_id"])))
    seed_report_snapshot(engine, module, uuid.UUID(str(daily["job_id"])))

    executive = auth_headers("executive_viewer")
    listed = client.get("/api/v1/sourcing/reports", headers=executive)
    assert listed.status_code == 200
    ids = {item["report_id"] for item in listed.json()["items"]}
    assert daily["report_id"] in ids
    assert monthly["report_id"] not in ids

    draft_detail = client.get(
        f"/api/v1/sourcing/reports/{monthly['report_id']}",
        headers=executive,
    )
    draft_export = client.get(
        f"/api/v1/sourcing/reports/{monthly['report_id']}/export",
        headers=executive,
    )
    assert draft_detail.status_code == 404
    assert draft_export.status_code == 404

    analyst = auth_headers("operations_analyst")
    assert (
        client.get(
            f"/api/v1/sourcing/reports/{monthly['report_id']}",
            headers=analyst,
        ).status_code
        == 200
    )
    analyst_draft_export = client.get(
        f"/api/v1/sourcing/reports/{monthly['report_id']}/export",
        headers=analyst,
    )
    assert analyst_draft_export.status_code == 200
    csv_export = client.get(
        f"/api/v1/sourcing/reports/{daily['report_id']}/export?format=csv",
        headers=executive,
    )
    assert csv_export.status_code == 200
    assert csv_export.headers["content-type"].startswith("text/csv")


def test_manager_validation_uses_authenticated_identity(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, module = bi_client
    submitted = _submit(
        client,
        report_type="monthly_executive_summary",
        start=date(2026, 1, 1),
        end=date(2026, 1, 31),
        idempotency_key="manager-validation",
    )
    engine = sourcing_services(client).engine
    seed_report_snapshot(engine, module, uuid.UUID(str(submitted["job_id"])))

    forbidden = client.post(
        f"/api/v1/sourcing/reports/{submitted['report_id']}/validate",
        json={"target_status": "PUBLISHED"},
        headers=auth_headers("operations_analyst", subject="analyst-1"),
    )
    assert forbidden.status_code == 403

    validation_correlation_id = "validation-request-0001"
    validated = client.post(
        f"/api/v1/sourcing/reports/{submitted['report_id']}/validate",
        json={"target_status": "PUBLISHED", "notes": "Reviewed."},
        headers={
            **auth_headers("operations_manager", subject="manager-7"),
            "X-Correlation-ID": validation_correlation_id,
        },
    )
    assert validated.status_code == 200
    assert validated.json()["publication_status"] == "PUBLISHED"
    assert validated.json()["validated_by"] == "manager-7"
    assert validated.json()["validation_notes"] == "Reviewed."
    assert validated.json()["validation_correlation_id"] == validation_correlation_id
    assert validated.json()["correlation_id"] == submitted["correlation_id"]
    assert validated.json()["correlation_id"] != validated.json()["validation_correlation_id"]


def test_api_json_export_matches_stage4_projection(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, module = bi_client
    submitted = _submit(
        client,
        report_type="daily_operational_digest",
        start=date(2026, 1, 14),
        end=date(2026, 1, 14),
        idempotency_key="json-export",
    )
    engine = sourcing_services(client).engine
    seed_report_snapshot(engine, module, uuid.UUID(str(submitted["job_id"])))
    report = sourcing_services(client).report_run_store.get(uuid.UUID(str(submitted["report_id"])))
    assert report is not None
    expected = ReportProjectionService().to_json(report)

    response = client.get(
        f"/api/v1/sourcing/reports/{submitted['report_id']}/export",
        headers=auth_headers("operations_analyst"),
    )

    assert response.status_code == 200
    assert response.content == expected
    assert response.headers["content-type"].startswith("application/json")


def test_api_csv_export_matches_stage4_projection(
    bi_client: tuple[TestClient, SourcingModuleContract],
) -> None:
    client, module = bi_client
    submitted = _submit(
        client,
        report_type="daily_operational_digest",
        start=date(2026, 1, 14),
        end=date(2026, 1, 14),
        idempotency_key="csv-export",
    )
    service_container = sourcing_services(client)
    seed_report_snapshot(
        service_container.engine,
        module,
        uuid.UUID(str(submitted["job_id"])),
    )
    report = service_container.report_run_store.get(uuid.UUID(str(submitted["report_id"])))
    assert report is not None
    expected = ReportProjectionService().to_csv(report)

    response = client.get(
        f"/api/v1/sourcing/reports/{submitted['report_id']}/export?format=csv",
        headers=auth_headers("operations_analyst"),
    )

    assert response.status_code == 200
    assert response.content == expected
    assert response.headers["content-type"].startswith("text/csv")
