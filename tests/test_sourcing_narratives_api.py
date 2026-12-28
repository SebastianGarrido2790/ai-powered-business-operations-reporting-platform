"""API tests for narratives + executive gate (SDD 004 FR-RN-08/09/10)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
import sqlalchemy as _sa
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from app.core.config import Settings
from app.core.reporting import DataSnapshotRef, PublicationStatus, ReportingPeriod
from app.core.security.identity import AuthenticatedIdentity
from app.core.security.permissions import CanonicalRole
from app.core.security.tokens import create_test_token
from app.main import create_app
from app.modules.sourcing.module import create_sourcing_module
from app.modules.sourcing.reporting.narratives.schemas import NarrativeOutput
from app.modules.sourcing.reporting.narratives.store import NarrativeStore
from app.modules.sourcing.reporting.types import ReportGenerationStatus, ReportRun, ReportType
from app.modules.sourcing.services import SourcingServices

pytestmark = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)

CLEANUP = (
    "TRUNCATE TABLE analytics_sourcing.report_narratives, "
    "analytics_sourcing.report_runs, analytics_sourcing.refresh_runs, "
    "platform.llm_executions, platform.job_attempts, platform.idempotency_keys, "
    "platform.jobs CASCADE"
)


def _headers(role: CanonicalRole) -> dict[str, str]:
    identity = AuthenticatedIdentity(subject=f"user-{role.value}", roles=frozenset({role.value}))
    return {"Authorization": f"Bearer {create_test_token(identity)}"}


def _seed_report(engine: Engine) -> uuid.UUID:
    with engine.begin() as connection:
        connection.execute(sa.text(CLEANUP))
        job_id = uuid.uuid4()
        connection.execute(
            sa.text(
                "INSERT INTO platform.jobs (id, job_type, payload, status) "
                "VALUES (:id, 'sourcing.report_generation', '{}'::jsonb, 'SUCCEEDED')"
            ),
            {"id": str(job_id)},
        )
        refresh_id = uuid.uuid4()
        connection.execute(
            sa.text(
                "INSERT INTO analytics_sourcing.refresh_runs "
                "(refresh_run_id, job_id, status, data_cutoff_at, kpi_catalog_version, "
                "sla_catalog_version, sla_config_hash, started_at) "
                "VALUES (:id, :job_id, 'SUCCEEDED', now(), '1.0.0', '1.0.0', 'hash', now())"
            ),
            {"id": str(refresh_id), "job_id": str(job_id)},
        )
        report_id = uuid.uuid4()
        connection.execute(
            sa.text(
                "INSERT INTO analytics_sourcing.report_runs "
                "(id, job_id, report_type, period_start, period_end, "
                "data_cutoff_at, analytics_refresh_run_id, revision_number, "
                "idempotency_key, submitted_by, kpi_catalog_version, "
                "kpi_snapshot, risk_summary, evidence_refs, generation_status, "
                "publication_status, started_at) VALUES "
                "(:id, :job_id, 'monthly_executive_summary', '2026-09-01', '2026-09-30', "
                "now(), :refresh_id, 1, 'seed-key', 'tester', '1.0.0', "
                "'{\"kpis\": []}'::jsonb, '{}'::jsonb, '{}'::jsonb, "
                "'COMPLETED', 'DRAFT', now())"
            ),
            {"id": str(report_id), "job_id": str(job_id), "refresh_id": str(refresh_id)},
        )
    return report_id


def _report_obj(report_id: uuid.UUID, refresh_id: uuid.UUID) -> ReportRun:
    return ReportRun(
        id=report_id,
        job_id=uuid.uuid4(),
        report_type=ReportType.MONTHLY_EXECUTIVE_SUMMARY,
        period=ReportingPeriod(
            period_start=date(2026, 9, 1),
            period_end=date(2026, 9, 30),
            cadence=ReportType.MONTHLY_EXECUTIVE_SUMMARY.cadence,
        ),
        supplier_id=None,
        data_snapshot=DataSnapshotRef(
            snapshot_id=refresh_id,
            data_cutoff_at=datetime.now(UTC),
            kpi_catalog_version="1.0.0",
            sla_catalog_version="1.0.0",
        ),
        revision_number=1,
        idempotency_key="seed-key",
        submitted_by="tester",
        correlation_id=None,
        kpi_snapshot={},
        risk_summary={},
        evidence_refs={},
        narrative=None,
        generation_status=ReportGenerationStatus.COMPLETED,
        publication_status=PublicationStatus.DRAFT,
        validated_by=None,
        validated_at=None,
        validation_correlation_id=None,
        validation_notes=None,
        error_code=None,
        error_message=None,
        started_at=datetime.now(UTC),
        completed_at=None,
        duration_ms=None,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


@pytest.fixture
def client_and_store(sourcing_engine: Engine) -> Iterator[tuple[TestClient, NarrativeStore]]:
    report_id = _seed_report(sourcing_engine)
    module = create_sourcing_module()
    services = SourcingServices(engine=sourcing_engine, job_store=None, module=module)
    app = create_app(Settings(DATABASE_URL=os.environ["BOPF_TEST_DATABASE_URL"]))
    app.state.sourcing_services = services
    with TestClient(app) as client:
        yield client, services.narrative_store
    _ = report_id
    with sourcing_engine.begin() as connection:
        connection.execute(sa.text(CLEANUP))


def _seed_narrative(
    store: NarrativeStore, report_id: uuid.UUID, *, grounding: str = "PASSED"
) -> dict[str, object]:
    with store._engine.connect() as connection:
        refresh_id = connection.execute(
            _sa.text(
                "SELECT analytics_refresh_run_id FROM analytics_sourcing.report_runs WHERE id=:id"
            ),
            {"id": str(report_id)},
        ).scalar_one()
    report = _report_obj(report_id, uuid.UUID(str(refresh_id)))
    job_id = uuid.uuid4()
    with store._engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO platform.jobs (id, job_type, payload, status) "
                "VALUES (:id, 'sourcing.report_narrative_generation', '{}'::jsonb, 'SUCCEEDED')"
            ),
            {"id": str(job_id)},
        )
    output = NarrativeOutput.model_validate(
        {
            "sections": [
                {
                    "section": "summary",
                    "claims": [{"text": "Summary.", "fact_refs": []}],
                }
            ]
        }
    )
    row, _ = store.record_narrative(
        report=report,
        job_id=job_id,
        llm_execution_id=None,
        correlation_id=None,
        submitted_by="tester",
        idempotency_key=f"seed-narrative-{grounding}-{uuid.uuid4()}",
        prompt_version="narr-v1",
        schema_version="1.0.0",
        model_id="fake-model",
        fact_sheet_hash="sha256:seed",
        anomaly_context_status="unavailable",
        output=output,
        grounding_status=grounding,
        grounding_errors=[] if grounding == "PASSED" else [{"code": "x"}],
    )
    return row


def test_submit_and_list_hiding(
    client_and_store: tuple[TestClient, NarrativeStore],
) -> None:
    client, store = client_and_store
    with store._engine.connect() as connection:
        rid = connection.execute(
            sa.text("SELECT id FROM analytics_sourcing.report_runs LIMIT 1")
        ).scalar_one()
    report_id = uuid.UUID(str(rid))
    submitted = client.post(
        f"/api/v1/sourcing/reports/{report_id}/narratives",
        json={"idempotency_key": "api-key-1"},
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    assert submitted.status_code == 201

    row = _seed_narrative(store, report_id)
    executive = client.get(
        f"/api/v1/sourcing/reports/{report_id}/narratives",
        headers=_headers(CanonicalRole.EXECUTIVE_VIEWER),
    )
    assert executive.status_code == 200
    assert executive.json()["items"] == []  # DRAFT hidden

    manager = client.get(
        f"/api/v1/sourcing/reports/{report_id}/narratives",
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    assert len(manager.json()["items"]) == 1
    assert manager.json()["items"][0]["ai_generated"] is True
    _ = row


def test_review_rbac_and_failed_grounding_block(
    client_and_store: tuple[TestClient, NarrativeStore],
) -> None:
    client, store = client_and_store
    with store._engine.connect() as connection:
        rid = connection.execute(
            sa.text("SELECT id FROM analytics_sourcing.report_runs LIMIT 1")
        ).scalar_one()
    report_id = uuid.UUID(str(rid))
    failed = _seed_narrative(store, report_id, grounding="FAILED")
    failed_url = f"/api/v1/sourcing/reports/{report_id}/narratives/{failed['narrative_id']}/review"
    blocked = client.post(
        failed_url,
        json={"action": "VALIDATED"},
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    assert blocked.status_code == 409

    passed = _seed_narrative(store, report_id, grounding="PASSED")
    passed_url = f"/api/v1/sourcing/reports/{report_id}/narratives/{passed['narrative_id']}/review"
    denied = client.post(
        passed_url,
        json={"action": "VALIDATED"},
        headers=_headers(CanonicalRole.OPERATIONS_ANALYST),
    )
    assert denied.status_code == 403
    allowed = client.post(
        passed_url,
        json={"action": "VALIDATED"},
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    assert allowed.status_code == 200
    assert allowed.json()["review_status"] == "VALIDATED"
    assert allowed.json()["reviewed_by"] == "user-operations_manager"
