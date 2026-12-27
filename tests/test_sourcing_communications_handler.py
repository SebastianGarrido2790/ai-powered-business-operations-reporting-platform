"""Handler tests for sourcing.message_processing (SDD 003 FR-CI-07)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Engine

from app.core.llm.fake import FakeLlmClient
from app.core.llm.gateway import LlmGateway
from app.core.llm.types import LlmSettings
from app.core.persistence.job_store import JobClaim
from app.modules.sourcing.communications.handler import MessageProcessingHandler
from app.modules.sourcing.communications.lookup import PostgresEntityLookup
from app.modules.sourcing.communications.routing import load_routing_policy
from app.modules.sourcing.communications.store import CommunicationStore
from app.workers.dispatcher import PermanentJobError, TransientJobError

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "sourcing" / "ai_routing.yaml"
requires_database = pytest.mark.skipif(
    not __import__("os").environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database


@pytest.fixture
def seeded(sourcing_engine: Engine) -> Iterator[Engine]:
    """Seed one supplier + PO, truncate comms tables around the test."""
    from app.modules.sourcing.validation.normalize import normalize_supplier_key

    with sourcing_engine.begin() as connection:
        connection.execute(
            sa.text(
                "TRUNCATE TABLE sourcing.message_ai_assessments, "
                "sourcing.supplier_messages, platform.llm_executions, "
                "platform.job_attempts, platform.idempotency_keys, platform.jobs CASCADE"
            )
        )
        # Curated rows require provenance (ingestion run + source record) FKs.
        run_id, record_id = uuid.uuid4(), uuid.uuid4()
        job_id = uuid.uuid4()
        connection.execute(
            sa.text(
                "INSERT INTO platform.jobs (id, job_type, payload, status) "
                "VALUES (:id, 'sourcing.ingestion', '{}'::jsonb, 'SUCCEEDED')"
            ),
            {"id": str(job_id)},
        )
        connection.execute(
            sa.text(
                "INSERT INTO sourcing.ingestion_runs "
                "(id, job_id, source_id, entity_types, idempotency_key, submitted_by) "
                "VALUES (:id, :job_id, 'test_seed', "
                "ARRAY['supplier','purchase_order'], :key, 'tester')"
            ),
            {"id": str(run_id), "job_id": str(job_id), "key": f"seed-{run_id}"},
        )
        connection.execute(
            sa.text(
                "INSERT INTO sourcing.source_records "
                "(id, ingestion_run_id, source_id, entity_type, record_key, "
                "raw_payload, provenance) "
                "VALUES (:id, :run_id, 'test_seed', 'supplier', 'seed-1', "
                "'{}'::jsonb, '\"test\"'::jsonb)"
            ),
            {"id": str(record_id), "run_id": str(run_id)},
        )
        supplier_id = uuid.uuid4()
        provenance = (
            "'test_seed', 'sup-seed', :run_id, :run_id, :record_id, now(), 'VALID', 'CONFIRMED'"
        )
        connection.execute(
            sa.text(
                "INSERT INTO sourcing.suppliers "
                "(id, origin_source_id, origin_external_record_id, "
                "first_ingestion_run_id, last_ingestion_run_id, "
                "latest_source_record_id, processed_at, validation_status, "
                "reconciliation_status, name, normalized_name_key) "
                f"VALUES (:id, {provenance}, 'Synthetic Supplier 01', :key)"
            ),
            {
                "id": str(supplier_id),
                "run_id": str(run_id),
                "record_id": str(record_id),
                "key": normalize_supplier_key("Synthetic Supplier 01"),
            },
        )
        po_id = uuid.uuid4()
        connection.execute(
            sa.text(
                "INSERT INTO sourcing.purchase_orders "
                "(id, origin_source_id, origin_external_record_id, "
                "first_ingestion_run_id, last_ingestion_run_id, "
                "latest_source_record_id, processed_at, validation_status, "
                "reconciliation_status, purchase_order_number, supplier_id) "
                f"VALUES (:id, {provenance}, 'SYN-PO-0001', :sid)"
            ),
            {
                "id": str(po_id),
                "run_id": str(run_id),
                "record_id": str(record_id),
                "sid": str(supplier_id),
            },
        )
    try:
        yield sourcing_engine
    finally:
        with sourcing_engine.begin() as connection:
            connection.execute(
                sa.text(
                    "TRUNCATE TABLE sourcing.message_ai_assessments, "
                    "sourcing.supplier_messages, platform.llm_executions, "
                    "platform.job_attempts, platform.idempotency_keys, platform.jobs CASCADE"
                )
            )
            connection.execute(sa.text("DELETE FROM sourcing.purchase_orders"))
            connection.execute(sa.text("DELETE FROM sourcing.suppliers"))


def _handler(engine: Engine, client: FakeLlmClient) -> MessageProcessingHandler:
    gateway = LlmGateway(client, LlmSettings(provider="fake", model_id="fake-model"))
    return MessageProcessingHandler(
        gateway=gateway,
        store=CommunicationStore(engine),
        lookup=PostgresEntityLookup(engine),
        routing=load_routing_policy(CONFIG),
    )


def _submit(
    engine: Engine, body: str = "PO SYN-PO-0001 delayed to 2026-03-01"
) -> tuple[dict[str, object], object]:
    store = CommunicationStore(engine)
    row, job, _created = store.submit(
        source_id="synthetic_communications",
        external_message_id=f"EXT-{uuid.uuid4()}",
        body=body,
        subject="Delay",
        sender_identifier="SYN-SUP-01",
        received_at=None,
        data_origin="synthetic",
        submitted_by="tester",
        correlation_id="corr-handler",
    )
    assert job is not None
    return row, job


def _claim(job: object) -> JobClaim:
    from datetime import UTC, datetime, timedelta

    return JobClaim(
        job_id=job.id,  # type: ignore[attr-defined]
        job_type="sourcing.message_processing",
        payload=dict(job.payload),  # type: ignore[attr-defined]
        attempt_number=1,
        max_attempts=3,
        correlation_id=job.correlation_id,  # type: ignore[attr-defined]
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )


def test_handler_classifies_and_routes_consequential(seeded: Engine) -> None:
    payload = {
        "intent": "delivery_delay",
        "suggested_urgency": "high",
        "referenced_po_numbers": ["SYN-PO-0001"],
        "mentioned_supplier_name": "Synthetic Supplier 01",
        "evidence_spans": ["PO SYN-PO-0001 delayed to 2026-03-01"],
        "advisory_confidence": "0.95",
    }
    client = FakeLlmClient()
    client.respond_payload(payload)
    client.respond_payload(payload)  # replay re-invokes gateway; store dedupes
    row, job = _submit(seeded)
    handler = _handler(seeded, client)
    result = handler(_claim(job))
    assert result["review_status"] == "PENDING_REVIEW"  # consequential intent
    # Idempotent replay: second call returns same assessment, no duplicate row.
    again = handler(_claim(job))
    assert again["assessment_id"] == result["assessment_id"]
    with seeded.connect() as connection:
        count = connection.execute(
            sa.text("SELECT count(*) FROM sourcing.message_ai_assessments")
        ).scalar_one()
    assert count == 1


def test_handler_transient_failure_maps_to_transient_job_error(seeded: Engine) -> None:
    from app.core.llm.errors import timeout_error

    client = FakeLlmClient()
    client.fail(timeout_error())
    _row, job = _submit(seeded)
    with pytest.raises(TransientJobError):
        _handler(seeded, client)(_claim(job))


def test_handler_permanent_failure_maps_to_permanent_job_error(seeded: Engine) -> None:
    client = FakeLlmClient()
    client.respond_raw("{broken json")
    _row, job = _submit(seeded)
    with pytest.raises(PermanentJobError):
        _handler(seeded, client)(_claim(job))


def test_handler_decodes_decimal_confidence(seeded: Engine) -> None:
    client = FakeLlmClient()
    client.respond_payload(
        {
            "intent": "general_inquiry",
            "referenced_po_numbers": [],
            "evidence_spans": ["PO SYN-PO-0001 delayed to 2026-03-01"],
            "advisory_confidence": "0.90",
        }
    )
    _row, job = _submit(seeded, body="PO SYN-PO-0001 delayed to 2026-03-01")
    result = _handler(seeded, client)(_claim(job))
    store = CommunicationStore(seeded)
    assessment = store.get_assessment(uuid.UUID(result["assessment_id"]))
    assert assessment is not None
    assert Decimal("0.90") == Decimal(str(assessment["advisory_confidence"]))
