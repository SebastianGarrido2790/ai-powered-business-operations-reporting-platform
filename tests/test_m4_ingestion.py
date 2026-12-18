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
import json
import os
import uuid
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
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
from app.modules.sourcing.analytics.inputs import read_curated_inputs
from app.modules.sourcing.anomaly import (
    UseCase,
    classify,
    load_anomaly_threshold_catalog,
    measure,
)
from app.modules.sourcing.anomaly_runtime.extraction import extract_observations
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


def _ingest_m4_dataset(
    ingestion_env: dict[str, Any],
) -> dict[str, uuid.UUID]:
    client: TestClient = ingestion_env["client"]
    worker: Worker = ingestion_env["worker"]
    generated: Path = ingestion_env["generated"]
    counts: dict[str, int] = ingestion_env["counts"]
    manager = _manager_headers()
    run_ids: dict[str, uuid.UUID] = {}

    for index, (entity, filename) in enumerate(UPLOAD_ORDER):
        response = client.post(
            "/api/v1/sourcing/ingestions/files",
            headers=manager,
            data={
                "source_id": SOURCE_ID,
                "entity_types": [entity],
                "idempotency_key": f"m4-stage6-{entity}-{index}",
            },
            files={"file": (filename, (generated / filename).read_bytes(), "text/csv")},
        )
        assert response.status_code == 201, response.text
        run_ids[entity] = uuid.UUID(response.json()["ingestion_id"])
        job = worker.run_once()
        assert job is not None
        assert job.status == JobStatus.SUCCEEDED.value

    engine: Engine = ingestion_env["engine"]
    for entity, table in (
        ("supplier", "suppliers"),
        ("requisition", "requisitions"),
        ("quote", "quotes"),
        ("purchase_order", "purchase_orders"),
        ("delivery", "deliveries"),
    ):
        with engine.connect() as connection:
            count = connection.execute(
                text(f"SELECT count(*) FROM sourcing.{table} WHERE origin_source_id = :source"),
                {"source": SOURCE_ID},
            ).scalar_one()
        assert count == counts[entity], (entity, count, counts[entity])
    return run_ids


def _expected_m4_signals(
    engine: Engine,
    detection_period: date,
) -> dict[tuple[str, str, str, str, str], dict[str, Any]]:
    inputs = read_curated_inputs(engine)
    catalog = load_anomaly_threshold_catalog(PROJECT_ROOT / "config" / "anomaly_thresholds.yaml")
    extracted = extract_observations(inputs, detection_period)
    expected: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}

    for use_case in UseCase:
        candidates = extracted.for_use_case(use_case)
        observations = [item.observation for item in candidates]
        lineage = {item.observation.entity_id: item for item in candidates}
        results = classify(use_case, detection_period, observations, catalog)
        for result in results:
            item = lineage[result.entity_id]
            key = (
                result.use_case.value,
                result.entity_type,
                result.entity_id,
                detection_period.isoformat(),
                result.detection_method,
            )
            basis = None if result.baseline_basis is None else result.baseline_basis.value
            evidence = result.evidence
            deviation = (
                None
                if result.deviation_value is None
                else result.deviation_value.quantize(Decimal("0.0001"))
            )
            baseline = (
                None
                if result.baseline_value is None
                else result.baseline_value.quantize(Decimal("0.0001"))
            )
            expected[key] = {
                "classification": result.classification.value,
                "severity": result.severity.value,
                "deviation_value": deviation,
                "baseline_value": baseline,
                "baseline_basis": basis,
                "detection_version": result.detection_version,
                "origin_source_id": item.origin_source_id,
                "window_start": evidence.window_start.isoformat(),
                "window_end": evidence.window_end.isoformat(),
                "observed_metric": format(measure(use_case, item.observation), "f"),
            }
    return expected


def _persisted_m4_signals(engine: Engine) -> dict[tuple[str, str, str, str, str], dict[str, Any]]:
    statement = text(
        """
        SELECT use_case, entity_type, entity_id::text, detection_period::text,
               detection_method, classification, severity, deviation_value,
               baseline_value, baseline_basis, detection_version, evidence
        FROM sourcing.anomaly_signals
        WHERE detection_period = :period
        """
    )
    persisted: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    with engine.connect() as connection:
        for row in connection.execute(statement, {"period": "2026-11-01"}).mappings():
            key = (
                str(row["use_case"]),
                str(row["entity_type"]),
                str(row["entity_id"]),
                str(row["detection_period"]),
                str(row["detection_method"]),
            )
            evidence = dict(row["evidence"])
            persisted[key] = {
                "classification": str(row["classification"]),
                "severity": str(row["severity"]),
                "deviation_value": (
                    None if row["deviation_value"] is None else Decimal(str(row["deviation_value"]))
                ),
                "baseline_value": (
                    None if row["baseline_value"] is None else Decimal(str(row["baseline_value"]))
                ),
                "baseline_basis": row["baseline_basis"],
                "detection_version": str(row["detection_version"]),
                "origin_source_id": evidence.get("origin_source_id"),
                "window_start": evidence.get("window_start"),
                "window_end": evidence.get("window_end"),
                "observed_metric": evidence.get("observed_metric"),
            }
    return persisted


def _reconciliation_discrepancies(
    expected: dict[tuple[str, str, str, str, str], dict[str, Any]],
    persisted: dict[tuple[str, str, str, str, str], dict[str, Any]],
) -> list[str]:
    discrepancies: list[str] = []
    for key in sorted(set(expected) | set(persisted)):
        if key not in expected:
            discrepancies.append(f"unexpected persisted signal: {key}")
            continue
        if key not in persisted:
            discrepancies.append(f"missing persisted signal: {key}")
            continue
        for field in (
            "classification",
            "severity",
            "deviation_value",
            "baseline_value",
            "baseline_basis",
            "detection_version",
            "origin_source_id",
            "window_start",
            "window_end",
            "observed_metric",
        ):
            actual = persisted[key].get(field)
            wanted = expected[key].get(field)
            if actual != wanted:
                discrepancies.append(
                    f"signal {key} field {field}: expected {wanted!r}, got {actual!r}"
                )
    return discrepancies


@pytest.mark.usefixtures("clean_sourcing_tables")
@requires_database
def test_m4_integrated_acceptance_and_one_time_falsification(
    ingestion_env: dict[str, Any],
) -> None:
    client: TestClient = ingestion_env["client"]
    worker: Worker = ingestion_env["worker"]
    engine: Engine = ingestion_env["engine"]
    analyst = _analyst_headers()
    manager = _manager_headers()

    with engine.begin() as connection:
        connection.execute(text("TRUNCATE TABLE sourcing.anomaly_signals"))

    _ingest_m4_dataset(ingestion_env)

    manifest = json.loads(
        (PROJECT_ROOT / "data" / "synthetic" / "manifest.json").read_text(encoding="utf-8")
    )
    curated = read_curated_inputs(engine)
    for label in manifest["anomalies"]:
        entity = str(label["entity"])
        key = str(label["key"])
        if entity == "delivery":
            aligned = key in set(curated.numbers.deliveries.values())
        elif entity == "purchase_order":
            aligned = key in set(curated.numbers.purchase_orders.values())
        elif entity == "quote":
            aligned = key in set(curated.numbers.quotes.values())
        elif entity == "requisition":
            aligned = key in set(curated.numbers.requisitions.values())
        else:
            aligned = any(
                row.origin_external_record_id == key for row in curated.snapshot.suppliers
            )
        assert aligned is True, (label["use_case"], key)

    submission = client.post(
        "/api/v1/sourcing/anomaly-detections",
        headers=manager,
        json={
            "idempotency_key": "m4-stage6-detection",
            "detection_period": "2026-11",
        },
    )
    assert submission.status_code == 201, submission.text
    job_id = submission.json()["job_id"]

    replay = client.post(
        "/api/v1/sourcing/anomaly-detections",
        headers=manager,
        json={
            "idempotency_key": "m4-stage6-detection",
            "detection_period": "2026-11",
        },
    )
    assert replay.status_code == 200
    assert replay.json()["job_id"] == job_id

    job = worker.run_once()
    assert job is not None
    assert job.status == JobStatus.SUCCEEDED.value

    replay_job = worker.run_once()
    assert replay_job is None

    with engine.connect() as connection:
        replay_signal_count = connection.execute(
            text("SELECT count(*) FROM sourcing.anomaly_signals")
        ).scalar_one()

    period = date(2026, 11, 1)
    expected = _expected_m4_signals(engine, period)
    persisted = _persisted_m4_signals(engine)
    discrepancies = _reconciliation_discrepancies(expected, persisted)
    assert discrepancies == [], discrepancies
    assert replay_signal_count == len(expected)

    api_items: list[dict[str, Any]] = []
    offset = 0
    while True:
        page = client.get(
            "/api/v1/sourcing/anomaly-signals",
            headers=analyst,
            params={
                "period_from": "2026-11-01",
                "period_to": "2026-11-01",
                "limit": 200,
                "offset": offset,
            },
        )
        assert page.status_code == 200, page.text
        body = page.json()
        api_items.extend(body["items"])
        if not body["has_more"]:
            break
        offset += body["limit"]

    assert len(api_items) == len(expected)
    api_by_key: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    for item in api_items:
        api_key = (
            str(item["use_case"]),
            str(item["entity_type"]),
            str(item["entity_id"]),
            str(item["detection_period"]),
            str(item["detection_method"]),
        )
        api_by_key[api_key] = {
            "classification": str(item["classification"]),
            "severity": str(item["severity"]),
            "deviation_value": (
                None if item["deviation_value"] is None else Decimal(str(item["deviation_value"]))
            ),
            "baseline_value": (
                None if item["baseline_value"] is None else Decimal(str(item["baseline_value"]))
            ),
            "baseline_basis": item["baseline_basis"],
            "detection_version": str(item["detection_version"]),
            "origin_source_id": item["evidence"].get("origin_source_id"),
            "window_start": item["evidence"].get("window_start"),
            "window_end": item["evidence"].get("window_end"),
            "observed_metric": item["evidence"].get("observed_metric"),
        }
    assert set(api_by_key) == set(expected)
    assert _reconciliation_discrepancies(expected, api_by_key) == []
    expected_order = sorted(
        set(expected),
        key=lambda ordered_key: (
            ordered_key[0],
            ordered_key[1],
            ordered_key[2],
            ordered_key[4],
        ),
    )
    assert [
        (
            str(item["use_case"]),
            str(item["entity_type"]),
            str(item["entity_id"]),
            str(item["detection_period"]),
            str(item["detection_method"]),
        )
        for item in api_items
    ] == [
        (ordered_key[0], ordered_key[1], ordered_key[2], ordered_key[3], ordered_key[4])
        for ordered_key in expected_order
    ]

    lead_page = client.get(
        "/api/v1/sourcing/anomaly-signals",
        headers=analyst,
        params={
            "use_case": "lead_time",
            "period_from": "2026-11-01",
            "period_to": "2026-11-01",
            "limit": 10,
            "offset": 0,
        },
    )
    assert lead_page.status_code == 200
    lead_body = lead_page.json()
    assert lead_body["limit"] == 10
    assert len(lead_body["items"]) == 10
    assert lead_body["has_more"] is True
    assert all(item["use_case"] == "lead_time" for item in lead_body["items"])

    anomaly_page = client.get(
        "/api/v1/sourcing/anomaly-signals",
        headers=analyst,
        params={
            "classification": "ANOMALY",
            "period_from": "2026-11-01",
            "period_to": "2026-11-01",
            "limit": 200,
            "offset": 0,
        },
    )
    assert anomaly_page.status_code == 200
    assert all(item["classification"] == "ANOMALY" for item in anomaly_page.json()["items"])

    view_by_key: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    with engine.connect() as connection:
        for row in connection.execute(
            text(
                """
                SELECT use_case, entity_type, entity_id::text, detection_period::text,
                       detection_method, classification, severity, deviation_value,
                       baseline_value, baseline_basis, detection_version, evidence
                FROM analytics_sourcing.v_anomaly_signals
                WHERE detection_period = :period
                """
            ),
            {"period": "2026-11-01"},
        ).mappings():
            view_key = (
                str(row["use_case"]),
                str(row["entity_type"]),
                str(row["entity_id"]),
                str(row["detection_period"]),
                str(row["detection_method"]),
            )
            evidence = dict(row["evidence"])
            view_by_key[view_key] = {
                "classification": str(row["classification"]),
                "severity": str(row["severity"]),
                "deviation_value": (
                    None if row["deviation_value"] is None else Decimal(str(row["deviation_value"]))
                ),
                "baseline_value": (
                    None if row["baseline_value"] is None else Decimal(str(row["baseline_value"]))
                ),
                "baseline_basis": row["baseline_basis"],
                "detection_version": str(row["detection_version"]),
                "origin_source_id": evidence.get("origin_source_id"),
                "window_start": evidence.get("window_start"),
                "window_end": evidence.get("window_end"),
                "observed_metric": evidence.get("observed_metric"),
            }
    assert set(view_by_key) == set(expected)
    assert _reconciliation_discrepancies(expected, view_by_key) == []

    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE bopf_bi_reader"))
        count = connection.execute(
            text(
                "SELECT count(*) FROM analytics_sourcing.v_anomaly_signals "
                "WHERE detection_period = '2026-11-01'"
            )
        ).scalar_one()
    assert count == len(expected)

    with pytest.raises(Exception) as denied:
        with engine.begin() as connection:
            connection.execute(text("SET LOCAL ROLE bopf_bi_reader"))
            connection.execute(text("SELECT count(*) FROM sourcing.anomaly_signals"))
    assert "permission denied" in str(denied.value).lower()

    normal_key = next(
        key for key, value in persisted.items() if value["classification"] == "NORMAL"
    )
    before = persisted[normal_key]["classification"]
    with engine.begin() as connection:
        result = connection.execute(
            text(
                """
                UPDATE sourcing.anomaly_signals
                SET classification = 'ANOMALY'
                WHERE use_case = :use_case
                  AND entity_type = :entity_type
                  AND entity_id = CAST(:entity_id AS uuid)
                  AND detection_period = :period
                  AND detection_method = :method
                  AND classification = 'NORMAL'
                """
            ),
            {
                "use_case": normal_key[0],
                "entity_type": normal_key[1],
                "entity_id": normal_key[2],
                "period": normal_key[3],
                "method": normal_key[4],
            },
        )
        assert result.rowcount == 1

    mutated = _persisted_m4_signals(engine)
    falsification = _reconciliation_discrepancies(expected, mutated)
    assert len(falsification) == 1, falsification
    assert str(normal_key) in falsification[0]
    assert "classification" in falsification[0]
    assert "ANOMALY" in falsification[0]

    with engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE sourcing.anomaly_signals
                SET classification = :before
                WHERE use_case = :use_case
                  AND entity_type = :entity_type
                  AND entity_id = CAST(:entity_id AS uuid)
                  AND detection_period = :period
                  AND detection_method = :method
                """
            ),
            {
                "before": before,
                "use_case": normal_key[0],
                "entity_type": normal_key[1],
                "entity_id": normal_key[2],
                "period": normal_key[3],
                "method": normal_key[4],
            },
        )

    restored = _persisted_m4_signals(engine)
    assert _reconciliation_discrepancies(expected, restored) == []
