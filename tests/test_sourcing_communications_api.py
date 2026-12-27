"""API tests for communication routes + RBAC (SDD 003 FR-CI-01/08/09)."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from app.core.config import Settings
from app.core.security.identity import AuthenticatedIdentity
from app.core.security.permissions import CanonicalRole
from app.core.security.tokens import create_test_token
from app.modules.sourcing.communications.store import CommunicationStore
from app.modules.sourcing.services import SourcingServices

pytestmark = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)


def _headers(role: CanonicalRole) -> dict[str, str]:
    identity = AuthenticatedIdentity(subject=f"user-{role.value}", roles=frozenset({role.value}))
    return {"Authorization": f"Bearer {create_test_token(identity)}"}


@pytest.fixture
def api_client(sourcing_engine: Engine) -> Iterator[tuple[TestClient, CommunicationStore]]:
    with sourcing_engine.begin() as connection:
        connection.execute(
            sa.text(
                "TRUNCATE TABLE sourcing.message_ai_assessments, "
                "sourcing.supplier_messages, platform.llm_executions, "
                "platform.job_attempts, platform.idempotency_keys, platform.jobs CASCADE"
            )
        )
    from app.modules.sourcing.module import create_sourcing_module

    module = create_sourcing_module()
    services = SourcingServices(engine=sourcing_engine, job_store=None, module=module)
    settings = Settings(DATABASE_URL=os.environ["BOPF_TEST_DATABASE_URL"])
    from app.main import create_app

    app = create_app(settings)
    app.state.sourcing_services = services
    with TestClient(app) as client:
        yield client, services.communication_store
    with sourcing_engine.begin() as connection:
        connection.execute(
            sa.text(
                "TRUNCATE TABLE sourcing.message_ai_assessments, "
                "sourcing.supplier_messages, platform.llm_executions, "
                "platform.job_attempts, platform.idempotency_keys, platform.jobs CASCADE"
            )
        )


BODY = "PO SYN-PO-0001 delayed to 2026-03-01. Please update planning."


def _payload(external_id: str) -> dict[str, Any]:
    return {
        "source_id": "synthetic_communications",
        "external_message_id": external_id,
        "subject": "Delay",
        "body": BODY,
        "sender_identifier": "SYN-SUP-01",
        "data_origin": "synthetic",
    }


def test_submit_201_duplicate_200_conflict_409(
    api_client: tuple[TestClient, CommunicationStore],
) -> None:
    client, _store = api_client
    ext = f"EXT-{uuid.uuid4()}"
    created = client.post(
        "/api/v1/sourcing/messages",
        json=_payload(ext),
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    assert created.status_code == 201
    assert created.json()["job_id"]

    duplicate = client.post(
        "/api/v1/sourcing/messages",
        json=_payload(ext),
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["message_id"] == created.json()["message_id"]

    conflict_payload = _payload(ext)
    conflict_payload["body"] = "different body"
    conflict = client.post(
        "/api/v1/sourcing/messages",
        json=conflict_payload,
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    assert conflict.status_code == 409


def test_executive_viewer_denied_message_reads(
    api_client: tuple[TestClient, CommunicationStore],
) -> None:
    client, _store = api_client
    ext = f"EXT-{uuid.uuid4()}"
    created = client.post(
        "/api/v1/sourcing/messages",
        json=_payload(ext),
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    assert created.status_code == 201
    message_id = created.json()["message_id"]

    denied_list = client.get(
        "/api/v1/sourcing/messages", headers=_headers(CanonicalRole.EXECUTIVE_VIEWER)
    )
    assert denied_list.status_code == 403
    denied_detail = client.get(
        f"/api/v1/sourcing/messages/{message_id}", headers=_headers(CanonicalRole.EXECUTIVE_VIEWER)
    )
    assert denied_detail.status_code == 403


def test_review_rbac_and_immutability(api_client: tuple[TestClient, CommunicationStore]) -> None:
    client, store = api_client
    ext = f"EXT-{uuid.uuid4()}"
    created = client.post(
        "/api/v1/sourcing/messages",
        json=_payload(ext),
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    message_id = uuid.UUID(created.json()["message_id"])
    job_id = uuid.UUID(created.json()["job_id"])
    from app.modules.sourcing.communications.schemas import CommunicationExtractionOutput
    from app.modules.sourcing.communications.taxonomy import Intent

    output = CommunicationExtractionOutput(
        intent=Intent.DELIVERY_DELAY,
        referenced_po_numbers=["SYN-PO-0001"],
        evidence_spans=[BODY],
        advisory_confidence=Decimal("0.95"),
    )
    assessment, _ = store.record_assessment(
        message_id=message_id,
        job_id=job_id,
        llm_execution_id=None,
        correlation_id="corr-review",
        prompt_version="comm-v1",
        schema_version="1.0.0",
        model_id="fake-model",
        output=output,
        entity_resolution={"purchase_order": "MATCHED"},
        validation={"passed": True},
        requires_review=True,
        review_reasons=["consequential_intent"],
    )
    assessment_id = assessment["assessment_id"]
    url = f"/api/v1/sourcing/messages/{message_id}/assessments/{assessment_id}/review"

    for role in (
        CanonicalRole.OPERATIONS_ANALYST,
        CanonicalRole.EXECUTIVE_VIEWER,
        CanonicalRole.PLATFORM_ADMIN,
        CanonicalRole.INTEGRATION_SERVICE,
    ):
        denied = client.post(url, json={"action": "APPROVED"}, headers=_headers(role))
        assert denied.status_code == 403, role

    allowed = client.post(
        url,
        json={
            "action": "CORRECTED",
            "notes": "date corrected after supplier call",
            "corrected_payload": {"intent": "delivery_delay"},
        },
        headers=_headers(CanonicalRole.OPERATIONS_MANAGER),
    )
    assert allowed.status_code == 200
    body = allowed.json()
    assert body["review_status"] == "CORRECTED"
    assert body["reviewed_by"] == "user-operations_manager"
    # Original AI output preserved alongside corrected_payload.
    assert body["intent"] == "delivery_delay"
    assert body["corrected_payload"] == {"intent": "delivery_delay"}
