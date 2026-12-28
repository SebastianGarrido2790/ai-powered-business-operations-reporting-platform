"""PostgreSQL TestClient harness for the SDD 005 BI and reporting routes."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.core.correlation.middleware import CorrelationIdMiddleware
from app.core.errors import register_error_handlers
from app.core.persistence.job_store import JobClaim, JobStore
from app.core.security import AuthenticatedIdentity, create_test_token
from app.modules.sourcing import SourcingModuleContract, create_sourcing_module
from app.modules.sourcing.analytics.handler import AnalyticsRefreshHandler
from app.modules.sourcing.analytics.store import PostgresAnalyticsStore
from app.modules.sourcing.reporting import ReportGenerationHandler
from app.modules.sourcing.reporting.builder import ReportSnapshotBuilder
from app.modules.sourcing.reporting.store import ReportRunStore
from app.modules.sourcing.services import SourcingServices
from support import analytics_cases

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SOURCES_FILE = PROJECT_ROOT / "config" / "sourcing" / "sources.yaml"
VALIDATION_FILE = PROJECT_ROOT / "config" / "sourcing" / "validation.yaml"
SLA_FILE = PROJECT_ROOT / "config" / "sourcing" / "slas.yaml"


def configured_sourcing_module(monkeypatch: Any) -> SourcingModuleContract:
    monkeypatch.setenv("SOURCING_SOURCES_FILE", str(SOURCES_FILE))
    monkeypatch.setenv("SOURCING_VALIDATION_FILE", str(VALIDATION_FILE))
    monkeypatch.setenv("SOURCING_SLA_FILE", str(SLA_FILE))
    return create_sourcing_module()


def clean_bi_state(engine: Engine) -> None:
    """Clear test-owned report jobs and snapshots without touching other platform jobs."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM platform.idempotency_keys WHERE job_id IN "
                "(SELECT id FROM platform.jobs WHERE job_type IN "
                "('sourcing.analytics_refresh', 'sourcing.report_generation'))"
            )
        )
        connection.execute(
            text(
                "DELETE FROM platform.jobs WHERE job_type IN "
                "('sourcing.analytics_refresh', 'sourcing.report_generation')"
            )
        )
        connection.execute(
            text(
                "TRUNCATE TABLE analytics_sourcing.report_narratives, "
                "analytics_sourcing.report_runs, "
                + ", ".join(
                    f"analytics_sourcing.{table}" for table in analytics_cases.ANALYTICS_TABLES
                )
            )
        )


def auth_headers(role: str, *, subject: str = "api-user") -> dict[str, str]:
    identity = AuthenticatedIdentity(subject=subject, roles=frozenset({role}))
    return {"Authorization": f"Bearer {create_test_token(identity)}"}


def sourcing_services(client: TestClient) -> SourcingServices:
    app = cast(FastAPI, client.app)
    return cast(SourcingServices, app.state.sourcing_services)


@contextmanager
def sourcing_bi_client(engine: Engine, module: SourcingModuleContract) -> Iterator[TestClient]:
    app = FastAPI()
    app.state.settings = Settings()
    app.add_middleware(CorrelationIdMiddleware)
    app.include_router(module.get_router(), prefix="/api/v1/sourcing")
    app.state.sourcing_services = SourcingServices(
        engine=engine,
        job_store=JobStore(engine),
        module=module,
    )
    register_error_handlers(app)
    with TestClient(app) as client:
        yield client


def seed_analytics_snapshot(engine: Engine, module: SourcingModuleContract) -> None:
    """Run the registered refresh handler against the Stage 3 API test database."""
    claim = JobClaim(
        job_id=uuid.uuid4(),
        job_type="sourcing.analytics_refresh",
        payload={},
        attempt_number=1,
        max_attempts=3,
        correlation_id=None,
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )
    handler = AnalyticsRefreshHandler(
        store=PostgresAnalyticsStore(engine),
        sla_catalog=module.sla_catalog,
        read_inputs=analytics_cases.inputs,
        budget_seconds=240,
    )
    handler(claim)


def seed_report_snapshot(
    engine: Engine,
    module: SourcingModuleContract,
    job_id: uuid.UUID,
) -> None:
    from app.core.persistence.job_store import JobRecord

    job = JobStore(engine).get_job_by_id(job_id)
    if not isinstance(job, JobRecord):
        raise ValueError("Report generation job was not found.")
    claim = JobClaim(
        job_id=job.id,
        job_type=job.job_type,
        payload=job.payload,
        attempt_number=1,
        max_attempts=job.max_attempts,
        correlation_id=job.correlation_id,
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )
    ReportGenerationHandler(
        engine=engine,
        store=ReportRunStore(engine),
        builder=ReportSnapshotBuilder(sla_catalog=module.sla_catalog),
    )(claim)
