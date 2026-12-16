"""PostgreSQL-gated ingestion test for the M4 synthetic dataset (SDD 001).

Governed by:
- SDD 001 AC-04/AC-09: every record is synthetic, ingests through the existing
  connector/worker path, quarantines no expected-valid row, and replays safely.
- FR-DF-15..18: thin-supplier / `INSUFFICIENT_DATA` inputs, missing dates as NULL,
  partial deliveries, cancelled PO, and unlinked records survive ingestion.
- INV-009: replay-safe ingestion; INV-014: provenance is preserved.
- FLAG-3: the five-entity `synthetic_sourcing` CSV source is loaded in isolation
  from `erp_master_data`.

Runs only with ``BOPF_TEST_DATABASE_URL`` set to a disposable database.
"""

from __future__ import annotations

import importlib.util
import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.persistence import JobStore
from app.core.persistence.models import JobStatus
from app.core.security import AuthenticatedIdentity, CanonicalRole, create_test_token
from app.main import create_app
from app.modules.sourcing import create_sourcing_module
from app.modules.sourcing.acquisition.files import FileAcquisitionService
from app.modules.sourcing.config.settings import SourcingSettings
from app.modules.sourcing.config.sources import SecretResolver
from app.modules.sourcing.ingestion.submission import SourcingSubmissionService
from app.modules.sourcing.persistence import (
    PostgresSourcingEntityStore,
    PostgresSourcingRecordStore,
    PostgresSourcingRunStore,
)
from app.modules.sourcing.services import SourcingServices
from app.workers.dispatcher import JobDispatcher
from app.workers.runner import Worker

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GENERATOR_PATH = PROJECT_ROOT / "data" / "synthetic" / "generator.py"

SOURCE_ID = "synthetic_sourcing"
UPLOAD_ORDER: tuple[tuple[str, str], ...] = (
    ("supplier", "suppliers.csv"),
    ("requisition", "requisitions.csv"),
    ("quote", "quotes.csv"),
    ("purchase_order", "purchase_orders.csv"),
    ("delivery", "deliveries.csv"),
)


def _load_generator() -> Any:
    spec = importlib.util.spec_from_file_location("m4_ingestion_generator", GENERATOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generator = _load_generator()


def _db_url() -> str:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    if url.startswith("postgresql+psycopg://"):
        return url
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def _manager_headers() -> dict[str, str]:
    identity = AuthenticatedIdentity(
        subject="m4-manager",
        roles=frozenset({CanonicalRole.OPERATIONS_MANAGER.value}),
    )
    return {"Authorization": f"Bearer {create_test_token(identity)}"}


def _analyst_headers() -> dict[str, str]:
    identity = AuthenticatedIdentity(
        subject="m4-analyst",
        roles=frozenset({CanonicalRole.OPERATIONS_ANALYST.value}),
    )
    return {"Authorization": f"Bearer {create_test_token(identity)}"}


@pytest.fixture
def ingestion_env(
    tmp_path: Path,
    sourcing_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[dict[str, Any]]:
    landing_dir = tmp_path / "landing"
    landing_dir.mkdir(parents=True, exist_ok=True)
    settings = SourcingSettings(landing_dir=landing_dir)
    acquisition = FileAcquisitionService(settings=settings)

    dataset = generator.build_dataset(generator.DEFAULT_SEED, generator.DEFAULT_CUTOFF)
    generated = tmp_path / "generated"
    generator.write_dataset(dataset, generated, tmp_path / "manifest.json")

    module = create_sourcing_module()
    module._settings = settings  # noqa: SLF001 - test wiring mirrors the Stage 8 harness
    module._landing_store = acquisition  # noqa: SLF001

    job_store = JobStore(sourcing_engine)
    run_store = PostgresSourcingRunStore(sourcing_engine)
    record_store = PostgresSourcingRecordStore(sourcing_engine)
    entity_store = PostgresSourcingEntityStore(sourcing_engine)

    registry = module._source_registry  # noqa: SLF001
    assert registry is not None

    submission_service = SourcingSubmissionService(
        run_store=run_store,
        job_store=job_store,
        session_factory=lambda: Session(sourcing_engine, expire_on_commit=False),
        source_registry=registry,
        secret_resolver=SecretResolver(env={}),
        landing_store=acquisition,
    )

    services = SourcingServices(
        engine=sourcing_engine,
        job_store=job_store,
        module=module,
        run_store=run_store,
        submission_service=submission_service,
        acquisition=acquisition,
        record_store=record_store,
        entity_store=entity_store,
    )

    app = create_app(Settings(DATABASE_URL=_db_url()))
    app.state.sourcing_services = services

    dispatcher = JobDispatcher(runtime=cast(Any, services))
    module.register_job_handlers(dispatcher)
    worker = Worker(store=job_store, dispatcher=dispatcher)

    with TestClient(app) as client:
        yield {
            "client": client,
            "worker": worker,
            "engine": sourcing_engine,
            "generated": generated,
            "manifest": dataset["manifest"],
            "counts": dataset["manifest"]["counts"],
        }


def _scalar(engine: Engine, sql: str, **params: Any) -> int:
    with engine.connect() as connection:
        return int(connection.execute(text(sql), params).scalar_one())


def _curated_count(engine: Engine, table: str) -> int:
    return _scalar(
        engine,
        f"SELECT count(*) FROM sourcing.{table} WHERE origin_source_id = :source",
        source=SOURCE_ID,
    )


@pytest.mark.usefixtures("clean_sourcing_tables")
@requires_database
def test_m4_synthetic_dataset_ingests_and_supports_fallback(
    ingestion_env: dict[str, Any],
) -> None:
    client: TestClient = ingestion_env["client"]
    worker: Worker = ingestion_env["worker"]
    engine: Engine = ingestion_env["engine"]
    generated: Path = ingestion_env["generated"]
    counts: dict[str, int] = ingestion_env["counts"]
    manifest: dict[str, Any] = ingestion_env["manifest"]
    manager = _manager_headers()
    analyst = _analyst_headers()

    run_ids: dict[str, uuid.UUID] = {}

    # 1. Upload and process each entity in relationship order.
    for index, (entity, filename) in enumerate(UPLOAD_ORDER):
        content = (generated / filename).read_bytes()
        response = client.post(
            "/api/v1/sourcing/ingestions/files",
            headers=manager,
            data={
                "source_id": SOURCE_ID,
                "entity_types": [entity],
                "idempotency_key": f"m4-{entity}-{index}",
            },
            files={"file": (filename, content, "text/csv")},
        )
        assert response.status_code == 201, response.text
        run_id = uuid.UUID(response.json()["ingestion_id"])
        run_ids[entity] = run_id

        job = worker.run_once()
        assert job is not None
        assert job.status == JobStatus.SUCCEEDED.value, job

        run = client.get(f"/api/v1/sourcing/ingestions/{run_id}", headers=analyst).json()
        assert run["status"] == "SUCCEEDED", run
        assert run["counts"]["received"] == counts[entity], (entity, run["counts"])
        assert run["counts"]["valid"] == counts[entity], (entity, run["counts"])
        assert run["counts"].get("quarantined", 0) == 0, (entity, run["counts"])

        issues = client.get(f"/api/v1/sourcing/ingestions/{run_id}/issues", headers=analyst).json()[
            "items"
        ]
        errors = [issue for issue in issues if issue["severity"] == "ERROR"]
        assert errors == [], (entity, errors)

    # 2. Curated counts match the manifest, and every row carries the synthetic origin.
    for entity, (_, table) in zip(
        ("supplier", "requisition", "quote", "purchase_order", "delivery"),
        (
            ("supplier", "suppliers"),
            ("requisition", "requisitions"),
            ("quote", "quotes"),
            ("purchase_order", "purchase_orders"),
            ("delivery", "deliveries"),
        ),
        strict=True,
    ):
        assert _curated_count(engine, table) == counts[entity], entity
    assert (
        _scalar(
            engine,
            "SELECT count(*) FROM sourcing.suppliers WHERE origin_source_id <> :source",
            source=SOURCE_ID,
        )
        == 0
    )

    # 3. Provenance is preserved onto curated suppliers.
    suppliers = client.get("/api/v1/sourcing/suppliers?page_size=100", headers=analyst).json()
    assert len(suppliers["items"]) == counts["supplier"]
    detail = client.get(
        f"/api/v1/sourcing/suppliers/{suppliers['items'][0]['id']}", headers=analyst
    ).json()
    assert detail["provenance"]["origin_source_id"] == SOURCE_ID
    assert detail["provenance"]["first_ingestion_run_id"] == str(run_ids["supplier"])

    # 4. Fallback inputs exist: every supplier has a category, thin suppliers have
    #    few observations, and one supplier has no quotes (INSUFFICIENT_DATA input).
    suppliers_missing_category = _scalar(
        engine,
        "SELECT count(*) FROM sourcing.suppliers "
        "WHERE origin_source_id = :source AND category IS NULL",
        source=SOURCE_ID,
    )
    assert suppliers_missing_category == 0

    thin = manifest["edge_cases"]["thin_suppliers"]
    for code in thin:
        deliveries = _scalar(
            engine,
            "SELECT count(*) FROM sourcing.deliveries d "
            "JOIN sourcing.purchase_orders p ON d.purchase_order_id = p.id "
            "JOIN sourcing.suppliers s ON p.supplier_id = s.id "
            "WHERE s.origin_external_record_id = :code",
            code=code,
        )
        assert deliveries < 20, (code, deliveries)

    no_quote_supplier = manifest["parameters"]["no_quote_supplier"]
    quotes = _scalar(
        engine,
        "SELECT count(*) FROM sourcing.quotes q "
        "JOIN sourcing.suppliers s ON q.supplier_id = s.id "
        "WHERE s.origin_external_record_id = :code",
        code=no_quote_supplier,
    )
    assert quotes == 0, (no_quote_supplier, quotes)

    # 5. Bounded quality cases survive ingestion as NULL, not fabricated values.
    missing_committed = _scalar(
        engine,
        "SELECT count(*) FROM sourcing.purchase_orders "
        "WHERE origin_source_id = :source AND committed_delivery_date IS NULL",
        source=SOURCE_ID,
    )
    assert missing_committed > 0
    missing_delivered = _scalar(
        engine,
        "SELECT count(*) FROM sourcing.deliveries "
        "WHERE origin_source_id = :source AND delivered_on IS NULL",
        source=SOURCE_ID,
    )
    assert missing_delivered > 0

    # 6. Replaying a file with a new idempotency key does not duplicate entities.
    supplier_content = (generated / "suppliers.csv").read_bytes()
    replay = client.post(
        "/api/v1/sourcing/ingestions/files",
        headers=manager,
        data={
            "source_id": SOURCE_ID,
            "entity_types": ["supplier"],
            "idempotency_key": "m4-supplier-replay",
        },
        files={"file": ("suppliers.csv", supplier_content, "text/csv")},
    )
    assert replay.status_code == 201, replay.text
    replay_run_id = uuid.UUID(replay.json()["ingestion_id"])

    replay_job = worker.run_once()
    assert replay_job is not None
    assert replay_job.status == JobStatus.SUCCEEDED.value

    assert _curated_count(engine, "suppliers") == counts["supplier"]
    replayed = client.get(
        f"/api/v1/sourcing/suppliers/{suppliers['items'][0]['id']}", headers=analyst
    ).json()
    assert replayed["provenance"]["first_ingestion_run_id"] == str(run_ids["supplier"])
    assert replayed["provenance"]["last_ingestion_run_id"] == str(replay_run_id)
