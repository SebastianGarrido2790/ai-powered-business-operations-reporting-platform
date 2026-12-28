"""Handler tests for report narratives (SDD 004 FR-RN-06, AC-02/04)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Engine

from app.core.llm.errors import LlmTransientError
from app.core.llm.fake import FakeLlmClient
from app.core.llm.gateway import LlmGateway
from app.core.llm.types import LlmSettings
from app.core.persistence.job_store import JobClaim
from app.modules.sourcing.reporting.narratives.handler import ReportNarrativeHandler
from app.modules.sourcing.reporting.narratives.store import NarrativeStore
from app.workers.dispatcher import PermanentJobError, TransientJobError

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


@pytest.fixture
def completed_report(sourcing_engine: Engine) -> Iterator[uuid.UUID]:
    with sourcing_engine.begin() as connection:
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
                "CAST(:kpi AS jsonb), CAST(:risk AS jsonb), CAST(:ev AS jsonb), "
                "'COMPLETED', 'DRAFT', now())"
            ),
            {
                "id": str(report_id),
                "job_id": str(job_id),
                "refresh_id": str(refresh_id),
                "kpi": '{"kpis": [{"kpi_code": "otd_rate", "value": "0.9234"}]}',
                "risk": '{"late_delivery_count": 3}',
                "ev": '{"late_deliveries": ["SYN-DLV-0001"]}',
            },
        )
    try:
        yield report_id
    finally:
        with sourcing_engine.begin() as connection:
            connection.execute(sa.text(CLEANUP))


def _handler(engine: Engine, client: FakeLlmClient) -> ReportNarrativeHandler:
    gateway = LlmGateway(client, LlmSettings(provider="fake", model_id="fake-model"))
    return ReportNarrativeHandler(gateway=gateway, store=NarrativeStore(engine))


def _claim(engine: Engine, report_id: uuid.UUID) -> JobClaim:
    job_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO platform.jobs (id, job_type, payload, status) "
                "VALUES (:id, 'sourcing.report_narrative_generation', '{}'::jsonb, 'RUNNING')"
            ),
            {"id": str(job_id)},
        )
    return JobClaim(
        job_id=job_id,
        job_type="sourcing.report_narrative_generation",
        payload={
            "report_id": str(report_id),
            "submitted_by": "tester",
            "idempotency_key": "narr-key-1",
        },
        attempt_number=1,
        max_attempts=3,
        correlation_id="corr-narr",
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )


def test_handler_generates_grounded_narrative(
    sourcing_engine: Engine, completed_report: uuid.UUID
) -> None:
    client = FakeLlmClient()
    client.respond_payload(
        {
            "sections": [
                {
                    "section": "kpi_highlights",
                    "claims": [
                        {
                            "text": "OTD rate was 0.9234 in the period.",
                            "fact_refs": ["kpi_snapshot.kpis[0].value"],
                        }
                    ],
                },
                {
                    "section": "risk_and_anomalies",
                    "claims": [
                        {
                            "text": "There were 3 late deliveries.",
                            "fact_refs": ["risk_summary.late_delivery_count"],
                        }
                    ],
                },
            ]
        }
    )
    result = _handler(sourcing_engine, client)(_claim(sourcing_engine, completed_report))
    assert result["grounding_status"] == "PASSED"
    assert result["review_status"] == "DRAFT"
    store = NarrativeStore(sourcing_engine)
    row = store.get(uuid.UUID(result["narrative_id"]))
    assert row is not None
    assert row["ai_generated"] is True
    assert row["anomaly_context_status"] == "unavailable"


def test_handler_flags_invented_numbers(
    sourcing_engine: Engine, completed_report: uuid.UUID
) -> None:
    client = FakeLlmClient()
    client.respond_payload(
        {
            "sections": [
                {
                    "section": "summary",
                    "claims": [
                        {
                            "text": "OTD improved to 99.9% this quarter.",
                            "fact_refs": ["kpi_snapshot.kpis[0].value"],
                        }
                    ],
                }
            ]
        }
    )
    result = _handler(sourcing_engine, client)(_claim(sourcing_engine, completed_report))
    assert result["grounding_status"] == "FAILED"


def test_handler_llm_outage_is_transient(
    sourcing_engine: Engine, completed_report: uuid.UUID
) -> None:
    from app.core.llm.errors import error_for_http_status

    client = FakeLlmClient()
    client.fail(error_for_http_status(503))
    with pytest.raises(TransientJobError):
        _handler(sourcing_engine, client)(_claim(sourcing_engine, completed_report))
    with sourcing_engine.connect() as connection:
        count = connection.execute(
            sa.text("SELECT count(*) FROM analytics_sourcing.report_narratives")
        ).scalar_one()
    assert count == 0  # deterministic report row untouched


def test_handler_malformed_output_is_permanent(
    sourcing_engine: Engine, completed_report: uuid.UUID
) -> None:
    client = FakeLlmClient()
    client.respond_raw("{broken")
    with pytest.raises(PermanentJobError):
        _handler(sourcing_engine, client)(_claim(sourcing_engine, completed_report))
    assert issubclass(LlmTransientError, Exception)
