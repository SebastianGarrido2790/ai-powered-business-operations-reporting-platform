"""SDD 007 integrated acceptance: ingest -> refresh -> BI views -> reports -> API.

Runs only with BOPF_TEST_DATABASE_URL. Dataset: tests/support/m3_dataset.py.
Oracle: tests/support/m3_ground_truth.py (independent, no production KPI imports).
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from support import m3_dataset as ds
from support import m3_ground_truth as oracle
from support.erp_stub import STUB_TOKEN
from support.sourcing_bi_api import auth_headers, clean_bi_state

from app.core.config import Settings
from app.core.connectors import ConnectorType
from app.core.persistence import JobStore
from app.core.persistence.models import JobStatus
from app.main import create_app
from app.modules.sourcing import create_sourcing_module
from app.modules.sourcing.acquisition.files import FileAcquisitionService
from app.modules.sourcing.config.settings import SourcingSettings
from app.modules.sourcing.config.sources import SourceDefinition, SourceRegistry
from app.modules.sourcing.persistence import (
    PostgresSourcingEntityStore,
    PostgresSourcingRecordStore,
    PostgresSourcingRunStore,
)
from app.modules.sourcing.reporting.projections import ReportProjectionService
from app.modules.sourcing.services import SourcingServices
from app.workers.dispatcher import JobDispatcher
from app.workers.runner import Worker

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database

MANAGER = auth_headers("operations_manager", subject="m3-manager")
ANALYST = auth_headers("operations_analyst", subject="m3-analyst")
EXECUTIVE = auth_headers("executive_viewer", subject="m3-executive")
CUTOFF_ISO = ds.DATA_CUTOFF_AT.isoformat()

SUPPLIER_KEY_BY_NAME: dict[tuple[str | None, str | None], tuple[str, str]] = {
    ("erp_master_data", "Synthetic Alpha"): oracle.ALPHA,
    ("erp_master_data", "Synthetic Beta"): oracle.BETA,
    ("erp_master_data", "Synthetic Gamma"): oracle.GAMMA,
    ("erp_master_data", "Synthetic Delta"): oracle.DELTA,
    ("erp_master_data", "Synthetic Pair ERP"): oracle.PAIR_ERP,
    ("supplier_file", "Synthetic Pair File"): oracle.PAIR_FILE,
}


def _db_url() -> str:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    if url.startswith("postgresql+psycopg://"):
        return url
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def _drain(worker: Worker, limit: int = 60) -> list[str]:
    statuses: list[str] = []
    for _ in range(limit):
        result = worker.run_once()
        if result is None:
            return statuses
        statuses.append(str(result.status))
    raise AssertionError(f"worker did not drain within {limit} jobs: {statuses}")


def _rows(engine: Engine, sql: str) -> list[dict[str, Any]]:
    with engine.connect() as conn:
        return [dict(row) for row in conn.execute(text(sql)).mappings()]


def _supplier_key(row: dict[str, Any]) -> tuple[str, str] | None:
    return SUPPLIER_KEY_BY_NAME.get((row.get("origin_source_id"), row.get("supplier_name")))


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _assert_kpi_tuple(actual: dict[str, Any], expected: tuple[object, ...], label: str) -> None:
    value, numerator, denominator, eligible, excluded, unlinked, warning = expected
    # agg values are stored Numeric(18,4); compare at the stored scale while
    # numerator/denominator stay exact.
    expected_value = None if value is None else Decimal(str(value)).quantize(Decimal("0.0001"))
    actual_value = _dec(actual["value"])
    assert (
        None if actual_value is None else actual_value.quantize(Decimal("0.0001"))
    ) == expected_value, label
    assert _dec(actual["numerator"]) == (None if numerator is None else Decimal(str(numerator))), (
        label,
        "numerator",
    )
    assert _dec(actual["denominator"]) == (
        None if denominator is None else Decimal(str(denominator))
    ), (label, "denominator")
    assert actual["eligible_count"] == eligible, (label, "eligible")
    assert actual["excluded_unmeasurable_count"] == excluded, (label, "excluded")
    assert actual["unlinked_count"] == unlinked, (label, "unlinked")
    assert actual["warning_included_count"] == warning, (label, "warning")


def _agg_snapshot(engine: Engine) -> list[tuple[Any, ...]]:
    rows = _rows(
        engine,
        "SELECT period_kind, period_start, period_end, kpi_code, origin_source_id, "
        "supplier_name, currency, value, numerator, denominator, eligible_count, "
        "excluded_unmeasurable_count, unlinked_count, warning_included_count "
        "FROM analytics_sourcing.agg_operational_kpis "
        "ORDER BY period_kind, period_start, kpi_code, origin_source_id, supplier_name, currency",
    )
    return [tuple(str(row[col]) if row[col] is not None else None for col in row) for row in rows]


def _oracle_mismatches(engine: Engine) -> list[str]:
    """Return localized oracle mismatches for global KPIs (empty == match)."""
    mismatches: list[str] = []
    rows = _rows(
        engine,
        "SELECT * FROM analytics_sourcing.v_operational_kpis WHERE supplier_id IS NULL",
    )
    by_key = {(str(row["period_start"]), str(row["kpi_code"])): row for row in rows}
    for period_key in oracle.MONTH_KEYS:
        for code, expected in oracle.expected_global(period_key).items():
            actual = by_key.get((period_key, code))
            if actual is None:
                mismatches.append(f"{period_key}/{code}: missing")
                continue
            try:
                _assert_kpi_tuple(actual, expected, f"{period_key}/{code}")
            except AssertionError as exc:
                mismatches.append(str(exc))
    return mismatches


@pytest.fixture(scope="module")
def m3(
    sourcing_engine: Engine, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[dict[str, Any]]:
    """Ingest the deterministic dataset and run one refresh at the fixed cutoff."""
    with sourcing_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE sourcing.message_ai_assessments, sourcing.supplier_messages, "
                "analytics_sourcing.report_narratives, "
                "sourcing.validation_issues, sourcing.source_records, "
                "sourcing.deliveries, sourcing.purchase_orders, sourcing.quotes, "
                "sourcing.requisitions, sourcing.suppliers, sourcing.ingestion_runs, "
                "platform.llm_executions, platform.job_attempts, "
                "platform.idempotency_keys, platform.jobs"
            )
        )
    clean_bi_state(sourcing_engine)

    landing_dir = tmp_path_factory.mktemp("m3-landing")
    settings = SourcingSettings(landing_dir=landing_dir)
    acquisition = FileAcquisitionService(settings=settings)
    registry = SourceRegistry(
        [
            SourceDefinition(
                source_id="supplier_file",
                connector_type=ConnectorType.CSV,
                authoritative_entities=["supplier"],
                external_id_field="supplier_code",
                options={"encoding": "utf-8", "delimiter": ",", "has_header": True},
            ),
            SourceDefinition(
                source_id="erp_master_data",
                connector_type=ConnectorType.REST,
                authoritative_entities=[
                    "supplier",
                    "requisition",
                    "quote",
                    "purchase_order",
                    "delivery",
                ],
                external_id_field="id",
                source_timestamp_field="updated_at",
                options={
                    "base_url": "http://erp-stub.test/api/erp/v1",
                    "entity_paths": {
                        "supplier": "/suppliers",
                        "requisition": "/requisitions",
                        "quote": "/quotes",
                        "purchase_order": "/purchase-orders",
                        "delivery": "/deliveries",
                    },
                    "page_size": 25,
                    "max_pages": 5,
                    "timeout_seconds": 10.0,
                },
                secret_refs={"token": "SOURCING_ERP_API_TOKEN"},
            ),
        ]
    )
    root = Path(__file__).resolve().parent.parent
    os.environ["SOURCING_ERP_API_TOKEN"] = STUB_TOKEN
    os.environ["SOURCING_SOURCES_FILE"] = str(root / "config/sourcing/sources.yaml")
    os.environ["SOURCING_VALIDATION_FILE"] = str(root / "config/sourcing/validation.yaml")
    os.environ["SOURCING_SLA_FILE"] = str(root / "config/sourcing/slas.yaml")

    module = create_sourcing_module()
    module._source_registry = registry  # noqa: SLF001 - test wiring mirrors Stage 8 harness
    module._settings = settings  # noqa: SLF001
    module._landing_store = acquisition  # noqa: SLF001
    transport = ds.build_m3_erp_transport()
    original_resolve = module.resolve_connector

    def resolve_with_transport(source_id: str, **kwargs: Any) -> Any:
        if source_id == "erp_master_data":
            kwargs["transport"] = transport
        return original_resolve(source_id, **kwargs)

    module.resolve_connector = resolve_with_transport  # type: ignore[method-assign]

    job_store = JobStore(sourcing_engine)
    services = SourcingServices(
        engine=sourcing_engine,
        job_store=job_store,
        module=module,
        run_store=PostgresSourcingRunStore(sourcing_engine),
        record_store=PostgresSourcingRecordStore(sourcing_engine),
        entity_store=PostgresSourcingEntityStore(sourcing_engine),
        acquisition=acquisition,
    )
    app = create_app(Settings(DATABASE_URL=_db_url()))
    app.state.sourcing_services = services
    dispatcher = JobDispatcher(runtime=cast(Any, services))
    module.register_job_handlers(dispatcher)
    worker = Worker(store=job_store, dispatcher=dispatcher)

    with TestClient(app) as client:
        erp_resp = client.post(
            "/api/v1/sourcing/ingestions",
            headers=MANAGER,
            json={
                "source_id": "erp_master_data",
                "entity_types": ["supplier", "requisition", "quote", "purchase_order", "delivery"],
                "idempotency_key": "m3-erp-1",
            },
        )
        assert erp_resp.status_code == 201, erp_resp.text
        csv_resp = client.post(
            "/api/v1/sourcing/ingestions/files",
            headers=MANAGER,
            data={
                "source_id": "supplier_file",
                "entity_types": ["supplier"],
                "idempotency_key": "m3-csv-1",
            },
            files={"file": ("suppliers.csv", ds.suppliers_csv_bytes(), "text/csv")},
        )
        assert csv_resp.status_code == 201, csv_resp.text
        statuses = _drain(worker)
        assert statuses == [JobStatus.SUCCEEDED.value] * 2, statuses

        refresh_resp = client.post(
            "/api/v1/sourcing/analytics/refresh",
            headers=ANALYST,
            json={"idempotency_key": "m3-refresh-1", "data_cutoff_at": CUTOFF_ISO},
        )
        assert refresh_resp.status_code == 201, refresh_resp.text
        assert refresh_resp.json()["created"] is True
        _drain(worker)

        yield {
            "client": client,
            "worker": worker,
            "engine": sourcing_engine,
            "module": module,
            "services": services,
            "erp_ingestion_id": erp_resp.json()["ingestion_id"],
            "csv_ingestion_id": csv_resp.json()["ingestion_id"],
            "refresh_job_id": refresh_resp.json()["job_id"],
        }


def test_ingestion_counts_and_provenance(m3: dict[str, Any]) -> None:
    client: TestClient = m3["client"]
    engine: Engine = m3["engine"]
    erp_run = client.get(
        f"/api/v1/sourcing/ingestions/{m3['erp_ingestion_id']}", headers=ANALYST
    ).json()
    assert erp_run["status"] == "SUCCEEDED"
    assert erp_run["counts"]["received"] == 59, erp_run["counts"]
    assert erp_run["counts"]["valid"] == 58, erp_run["counts"]
    assert erp_run["counts"]["quarantined"] == 1, erp_run["counts"]  # SYN-BAD
    csv_run = client.get(
        f"/api/v1/sourcing/ingestions/{m3['csv_ingestion_id']}", headers=ANALYST
    ).json()
    assert csv_run["counts"]["received"] == 1 and csv_run["counts"]["valid"] == 1
    suppliers = _rows(
        engine,
        "SELECT origin_source_id, origin_external_record_id AS external_record_id "
        "FROM analytics_sourcing.v_dim_suppliers ORDER BY 1,2",
    )
    keys = {(r["origin_source_id"], r["external_record_id"]) for r in suppliers}
    assert keys == set(oracle.SUPPLIERS), keys
    # Duplicate requisition_number inputs merge at promotion (identity
    # cascade): one curated SYN-REQ-DUP row with the latest requested_on.
    dup = _rows(
        engine,
        "SELECT requested_on FROM sourcing.requisitions WHERE requisition_number='SYN-REQ-DUP'",
    )
    assert len(dup) == 1 and str(dup[0]["requested_on"]) == "2026-02-04", dup


def test_refresh_run_lineage(m3: dict[str, Any]) -> None:
    engine: Engine = m3["engine"]
    rows = _rows(
        engine,
        "SELECT * FROM analytics_sourcing.refresh_runs WHERE status='SUCCEEDED'",
    )
    assert len(rows) == 1
    run = rows[0]
    assert str(run["data_cutoff_at"]).startswith("2026-06-30 23:59")
    assert run["kpi_catalog_version"] == "1.0.0"
    assert str(run["sla_catalog_version"]).startswith(
        "1.0.0"
    )  # resolved version carries config hash
    freshness = m3["client"].get("/api/v1/sourcing/analytics/freshness", headers=ANALYST)
    assert freshness.status_code == 200, freshness.text
    body = freshness.json()
    assert body["refresh_run_id"] == str(run["refresh_run_id"])
    assert body["data_cutoff_at"].startswith("2026-06-30T23:59")
    assert body["kpi_catalog_version"] == "1.0.0" and body["sla_catalog_version"].startswith(
        "1.0.0"
    )


def test_global_kpis_equal_oracle(m3: dict[str, Any]) -> None:
    assert _oracle_mismatches(m3["engine"]) == []


def test_supplier_scoped_kpis_equal_oracle(m3: dict[str, Any]) -> None:
    engine: Engine = m3["engine"]
    rows = _rows(
        engine, "SELECT * FROM analytics_sourcing.v_operational_kpis WHERE supplier_id IS NOT NULL"
    )
    actual: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        key = (str(row["period_start"]), _supplier_key(row), row["currency"], str(row["kpi_code"]))
        assert key[1] is not None, row
        actual[key] = row
    for code, table in (
        ("AVG_QUOTE_RESPONSE_DAYS", oracle.QUOTE_RESPONSE),
        ("PO_SPEND_BY_CURRENCY", oracle.PO_SPEND),
        ("QUOTE_TO_PO_PRICE_VARIANCE", oracle.PRICE_VARIANCE),
    ):
        for (period_key, supplier_key, currency), expected in table.items():
            actual_row = actual.get((period_key, supplier_key, currency, code))
            assert actual_row is not None, (code, period_key, supplier_key, currency)
            _assert_kpi_tuple(
                actual_row, expected, f"{code}/{period_key}/{supplier_key}/{currency}"
            )
    scoped_codes = {"AVG_QUOTE_RESPONSE_DAYS", "PO_SPEND_BY_CURRENCY", "QUOTE_TO_PO_PRICE_VARIANCE"}
    expected_keys = {
        (pk, sk, cur, code)
        for code, table in (
            ("AVG_QUOTE_RESPONSE_DAYS", oracle.QUOTE_RESPONSE),
            ("PO_SPEND_BY_CURRENCY", oracle.PO_SPEND),
            ("QUOTE_TO_PO_PRICE_VARIANCE", oracle.PRICE_VARIANCE),
        )
        for (pk, sk, cur) in table
    }
    actual_keys = {
        (str(row["period_start"]), _supplier_key(row), row["currency"], str(row["kpi_code"]))
        for row in rows
        if row["kpi_code"] in scoped_codes
    }
    assert actual_keys == expected_keys, actual_keys ^ expected_keys


def test_supplier_scorecards_and_risks_equal_oracle(m3: dict[str, Any]) -> None:
    engine: Engine = m3["engine"]
    rows = _rows(engine, "SELECT * FROM analytics_sourcing.v_supplier_performance")
    empty: tuple[object, ...] = (None, None, None, None, {})
    for row in rows:
        supplier_key = _supplier_key(row)
        assert supplier_key is not None, row
        key = (str(row["period_start"]), supplier_key)
        otd, lead, delay, quote, spend = oracle.PERFORMANCE.get(key, empty)
        label = f"perf/{key}"
        assert _dec(row["otd_rate"]) == (None if otd is None else Decimal(str(otd))), label
        assert _dec(row["average_lead_time_days"]) == (
            None if lead is None else Decimal(str(lead))
        ), label
        assert _dec(row["average_delay_days"]) == (
            None if delay is None else Decimal(str(delay))
        ), label
        assert _dec(row["average_quote_response_days"]) == (
            None if quote is None else Decimal(str(quote))
        ), label
        assert {k: str(v) for k, v in dict(row["spend_by_currency"] or {}).items()} == spend, label
        assert row["sla_applicable_case_count"] == 0, label
        assert row["sla_not_applicable_case_count"] == 3, label
    risks = _rows(engine, "SELECT * FROM analytics_sourcing.v_operational_risks")
    assert len(risks) == 1
    for column, expected in oracle.RISKS.items():
        assert risks[0][column] == expected, column
    sla_rows = _rows(
        engine,
        "SELECT sla_status, count(*) AS n FROM analytics_sourcing.v_sla_compliance GROUP BY 1",
    )
    assert sla_rows and all(r["sla_status"] == "NOT_APPLICABLE" for r in sla_rows), sla_rows


def test_fact_derived_fields_match_dataset(m3: dict[str, Any]) -> None:
    from datetime import date as _date

    engine: Engine = m3["engine"]
    # The fact view does not carry the external delivery number; compare the
    # full derived-field multiset against hand-derived dataset expectations.
    actual = sorted(
        (
            str(r["delivered_on"]),
            str(r["is_on_time"]),
            str(r["lead_time_days"]),
            str(r["delay_days"]),
        )
        for r in _rows(
            engine,
            "SELECT delivered_on, is_on_time, lead_time_days, delay_days "
            "FROM analytics_sourcing.v_fact_deliveries",
        )
    )
    pos = {r["po_number"]: r for r in ds.PURCHASE_ORDERS}
    expected: list[tuple[str, str, str, str]] = []
    for delivery in ds.DELIVERIES:
        if delivery.get("delivered_on") is None:
            expected.append(("None", "None", "None", "None"))
            continue
        po = pos[delivery["po_number"]]
        delivered = _date.fromisoformat(delivery["delivered_on"])
        committed = _date.fromisoformat(po["committed_delivery_date"])
        ordered = _date.fromisoformat(po["ordered_on"])
        expected.append(
            (
                str(delivered),
                str(delivered <= committed),
                str((delivered - ordered).days),
                str(max(0, (delivered - committed).days)),
            )
        )
    assert actual == sorted(expected)


def test_bi_reader_isolation(m3: dict[str, Any]) -> None:
    # A temporary login role in bopf_bi_reader is created, exercised via
    # SET ROLE (the SDD 006 contract-test pattern; host->container pg_hba
    # routing makes a real socket login unreliable in this environment),
    # then dropped.
    engine: Engine = m3["engine"]
    with engine.begin() as conn:
        conn.execute(text("DROP ROLE IF EXISTS m3_bi_login"))
        conn.execute(
            text(
                "CREATE ROLE m3_bi_login LOGIN PASSWORD 'm3-bi-test-password' "
                "IN ROLE bopf_bi_reader"
            )
        )
    try:
        views = [
            r["viewname"]
            for r in _rows(
                engine,
                "SELECT viewname FROM pg_views WHERE schemaname='analytics_sourcing'",
            )
        ]
        assert len(views) == 12, views
        with engine.connect() as conn:
            conn.execute(text("SET ROLE m3_bi_login"))
            for view in views:
                conn.execute(text(f'SELECT count(*) FROM analytics_sourcing."{view}"')).scalar()
            for statement in (
                "SELECT * FROM sourcing.suppliers",
                "SELECT * FROM platform.jobs",
                "SELECT * FROM analytics_sourcing.agg_operational_kpis",
                "INSERT INTO analytics_sourcing.v_operational_kpis DEFAULT VALUES",
                "DELETE FROM analytics_sourcing.v_operational_kpis",
                "UPDATE analytics_sourcing.v_operational_kpis SET value=1",
            ):
                nested = conn.begin_nested()
                try:
                    with pytest.raises(Exception) as excinfo:  # noqa: B017 - dialect errors vary
                        conn.execute(text(statement))
                    message = str(excinfo.value).lower()
                    assert (
                        "permission denied" in message
                        or "read-only" in message
                        or ("cannot" in message and "view" in message)
                    ), statement
                finally:
                    if nested.is_active:
                        nested.rollback()
            conn.execute(text("RESET ROLE"))
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP ROLE IF EXISTS m3_bi_login"))


def _submit_report(m3: dict[str, Any], report_type: str, start: str, end: str, key: str) -> Any:
    response = m3["client"].post(
        "/api/v1/sourcing/reports",
        headers=ANALYST,
        json={
            "report_type": report_type,
            "period_start": start,
            "period_end": end,
            "idempotency_key": key,
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["created"] is True
    return response


def test_all_four_report_types_and_exports(m3: dict[str, Any]) -> None:
    client: TestClient = m3["client"]
    worker: Worker = m3["worker"]
    cases = [
        ("daily_operational_digest", "2026-01-14", "2026-01-14", "m3-rpt-daily"),
        ("weekly_supplier_performance", "2026-01-01", "2026-01-07", "m3-rpt-weekly"),
        ("monthly_executive_summary", "2026-06-01", "2026-06-30", "m3-rpt-monthly"),
        ("on_demand", "2026-01-01", "2026-01-31", "m3-rpt-ondemand"),
    ]
    submitted: dict[str, Any] = {}
    for report_type, start, end, key in cases:
        submitted[report_type] = _submit_report(m3, report_type, start, end, key).json()
    _drain(worker)
    services: SourcingServices = m3["services"]
    for report_type, _start, _end, _key in cases:
        report_id = submitted[report_type]["report_id"]
        detail = client.get(f"/api/v1/sourcing/reports/{report_id}", headers=ANALYST)
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["generation_status"] == "COMPLETED", body
        assert body["data_cutoff_at"].startswith("2026-06-30T23:59"), body
        assert body["kpi_catalog_version"] == "1.0.0"
        assert body["kpi_snapshot"] is not None and body["evidence_refs"] is not None
        stored = services.report_run_store.get(uuid.UUID(report_id))
        assert stored is not None
        assert client.get(
            f"/api/v1/sourcing/reports/{report_id}/export", headers=ANALYST
        ).content == (ReportProjectionService().to_json(stored))
        assert client.get(
            f"/api/v1/sourcing/reports/{report_id}/export?format=csv", headers=ANALYST
        ).content == ReportProjectionService().to_csv(stored)
        if report_type == "monthly_executive_summary":
            m3["monthly_report_id"] = report_id
            quality = body["kpi_snapshot"].get("data_quality")
            assert quality, body["kpi_snapshot"].keys()
            first = quality[0] if isinstance(quality, list) else quality
            for component, expected in oracle.QUALITY.items():
                assert first.get(component) == expected, (component, first)


def test_executive_validation_flow(m3: dict[str, Any]) -> None:
    client: TestClient = m3["client"]
    report_id = m3["monthly_report_id"]
    listed = client.get("/api/v1/sourcing/reports", headers=EXECUTIVE).json()
    assert report_id not in {item["report_id"] for item in listed["items"]}
    assert client.get(f"/api/v1/sourcing/reports/{report_id}", headers=EXECUTIVE).status_code == 404
    assert (
        client.get(f"/api/v1/sourcing/reports/{report_id}/export", headers=EXECUTIVE).status_code
        == 404
    )

    validated = client.post(
        f"/api/v1/sourcing/reports/{report_id}/validate",
        headers=MANAGER,
        json={"target_status": "PUBLISHED", "notes": "SDD007 acceptance reviewed."},
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["publication_status"] == "PUBLISHED"
    assert validated.json()["validated_by"] == "m3-manager"
    assert validated.json()["validated_at"] is not None

    listed_after = client.get("/api/v1/sourcing/reports", headers=EXECUTIVE).json()
    assert report_id in {item["report_id"] for item in listed_after["items"]}
    assert client.get(f"/api/v1/sourcing/reports/{report_id}", headers=EXECUTIVE).status_code == 200


def test_api_equals_views(m3: dict[str, Any]) -> None:
    client: TestClient = m3["client"]
    engine: Engine = m3["engine"]
    page = client.get(
        "/api/v1/sourcing/kpis?period_kind=CUMULATIVE&limit=100", headers=ANALYST
    ).json()
    view_rows = _rows(
        engine,
        "SELECT kpi_code, currency, value FROM analytics_sourcing.v_operational_kpis "
        "WHERE period_kind='CUMULATIVE' AND period_start='2026-01-02' AND supplier_id IS NULL",
    )
    api_by_key = {(i["kpi_code"], i["currency"]): i["value"] for i in page["items"]}
    for row in view_rows:
        assert _dec(api_by_key[(row["kpi_code"], row["currency"])]) == _dec(row["value"]), row
    perf = client.get("/api/v1/sourcing/kpis/suppliers?limit=100", headers=ANALYST).json()
    assert perf["total"] == 6  # default CUMULATIVE grain: one row per supplier
    alpha = next(
        i
        for i in perf["items"]
        if i["period_start"] == "2026-01-02" and i["supplier_name"] == "Synthetic Alpha"
    )
    assert _dec(alpha["otd_rate"]) == Decimal("0.4000")
    assert alpha["spend_by_currency"] == {"USD": "352.0000"}


def test_refresh_and_report_replay_and_new_revision(m3: dict[str, Any]) -> None:
    client: TestClient = m3["client"]
    engine: Engine = m3["engine"]
    jobs_before = _rows(
        engine,
        "SELECT count(*) AS n FROM platform.jobs WHERE job_type='sourcing.analytics_refresh'",
    )[0]["n"]
    replay = client.post(
        "/api/v1/sourcing/analytics/refresh",
        headers=ANALYST,
        json={"idempotency_key": "m3-refresh-1", "data_cutoff_at": CUTOFF_ISO},
    )
    assert replay.status_code == 200 and replay.json()["created"] is False
    assert (
        _rows(
            engine,
            "SELECT count(*) AS n FROM platform.jobs WHERE job_type='sourcing.analytics_refresh'",
        )[0]["n"]
        == jobs_before
    )

    report_replay = client.post(
        "/api/v1/sourcing/reports",
        headers=ANALYST,
        json={
            "report_type": "on_demand",
            "period_start": "2026-01-01",
            "period_end": "2026-01-31",
            "idempotency_key": "m3-rpt-ondemand",
        },
    )
    assert report_replay.status_code == 200 and report_replay.json()["created"] is False

    before = _agg_snapshot(engine)
    new_refresh = client.post(
        "/api/v1/sourcing/analytics/refresh",
        headers=ANALYST,
        json={"idempotency_key": "m3-refresh-2", "data_cutoff_at": CUTOFF_ISO},
    )
    assert new_refresh.status_code == 201
    _drain(m3["worker"])
    assert _agg_snapshot(engine) == before  # deterministic same-cutoff rebuild

    revision2 = _submit_report(m3, "on_demand", "2026-01-01", "2026-01-31", "m3-rpt-ondemand-2")
    _drain(m3["worker"])
    assert revision2.json()["revision_number"] == 2
    detail = client.get(
        f"/api/v1/sourcing/reports/{revision2.json()['report_id']}", headers=ANALYST
    )
    assert detail.json()["generation_status"] == "COMPLETED"


def test_interrupted_refresh_preserves_snapshot_then_succeeds(m3: dict[str, Any]) -> None:
    from app.core.persistence.job_store import JobClaim
    from app.modules.sourcing.analytics.handler import AnalyticsRefreshHandler
    from app.modules.sourcing.analytics.store import PostgresAnalyticsStore
    from app.workers.dispatcher import PermanentJobError

    engine: Engine = m3["engine"]
    module = m3["module"]
    before = _agg_snapshot(engine)
    succeeded_before = _rows(
        engine,
        "SELECT refresh_run_id FROM analytics_sourcing.refresh_runs "
        "WHERE status='SUCCEEDED' ORDER BY started_at",
    )

    def exploding_inputs() -> Any:
        raise RuntimeError("simulated mid-refresh interruption")

    handler = AnalyticsRefreshHandler(
        store=PostgresAnalyticsStore(engine),
        sla_catalog=module.sla_catalog,
        read_inputs=exploding_inputs,
        budget_seconds=240,
    )
    claim = JobClaim(
        job_id=uuid.uuid4(),
        job_type="sourcing.analytics_refresh",
        payload={"data_cutoff_at": CUTOFF_ISO},
        attempt_number=1,
        max_attempts=3,
        correlation_id=None,
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )
    with pytest.raises(PermanentJobError):
        handler(claim)
    assert _agg_snapshot(engine) == before
    succeeded_after = _rows(
        engine,
        "SELECT refresh_run_id FROM analytics_sourcing.refresh_runs "
        "WHERE status='SUCCEEDED' ORDER BY started_at",
    )
    assert [str(r["refresh_run_id"]) for r in succeeded_after] == [
        str(r["refresh_run_id"]) for r in succeeded_before
    ]

    retry = m3["client"].post(
        "/api/v1/sourcing/analytics/refresh",
        headers=ANALYST,
        json={"idempotency_key": "m3-refresh-3", "data_cutoff_at": CUTOFF_ISO},
    )
    assert retry.status_code == 201
    _drain(m3["worker"])
    assert _agg_snapshot(engine) == before


def test_interrupted_report_exposes_no_partial_snapshot(m3: dict[str, Any]) -> None:
    from app.core.persistence.job_store import JobClaim
    from app.modules.sourcing.reporting import ReportGenerationHandler
    from app.modules.sourcing.reporting.store import ReportRunStore

    engine: Engine = m3["engine"]
    services: SourcingServices = m3["services"]
    submitted = _submit_report(
        m3, "on_demand", "2026-02-01", "2026-02-28", "m3-rpt-interrupted"
    ).json()
    report_id = uuid.UUID(submitted["report_id"])

    class ExplodingBuilder:
        def build(self, report: Any) -> Any:
            raise RuntimeError("simulated mid-generation interruption")

    handler = ReportGenerationHandler(
        engine=engine,
        store=ReportRunStore(engine),
        builder=cast(Any, ExplodingBuilder()),
    )
    claim = JobClaim(
        job_id=uuid.UUID(submitted["job_id"]),
        job_type="sourcing.report_generation",
        payload={
            "report_run_id": str(report_id),
            "report_type": "on_demand",
            "period_start": "2026-02-01",
            "period_end": "2026-02-28",
            "supplier_id": None,
        },
        attempt_number=1,
        max_attempts=3,
        correlation_id=None,
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )
    try:
        handler(claim)
    except Exception:  # handler may surface or record failure; assert state either way
        pass
    stored = services.report_run_store.get(report_id)
    assert stored is not None
    assert stored.generation_status.value == "FAILED", stored.generation_status
    assert stored.kpi_snapshot is None
    detail = m3["client"].get(f"/api/v1/sourcing/reports/{report_id}", headers=ANALYST)
    assert detail.json()["kpi_snapshot"] is None

    retry = _submit_report(m3, "on_demand", "2026-02-01", "2026-02-28", "m3-rpt-interrupted-retry")
    _drain(m3["worker"])
    body = (
        m3["client"]
        .get(f"/api/v1/sourcing/reports/{retry.json()['report_id']}", headers=ANALYST)
        .json()
    )
    assert body["generation_status"] == "COMPLETED" and body["kpi_snapshot"] is not None
    assert body["revision_number"] == 2
    february = body["kpi_snapshot"]["data_quality"]
    february_first = february[0] if isinstance(february, list) else february
    # Duplicate requisition_number inputs merge at promotion, so no
    # AMBIGUOUS curated link materializes in any bundle (see oracle note).
    assert february_first["ambiguous_by_entity"] == {}


def test_one_time_tamper_falsification(m3: dict[str, Any]) -> None:
    """Execution-plan falsification: +1 on one agg row must fail exactly there."""
    engine: Engine = m3["engine"]
    assert _oracle_mismatches(engine) == []
    with engine.begin() as conn:
        original = (
            conn.execute(
                text(
                    "SELECT id, value FROM analytics_sourcing.agg_operational_kpis "
                    "WHERE period_kind='CUMULATIVE' AND period_start='2026-01-02' "
                    "AND kpi_code='OTD_RATE' AND supplier_id IS NULL"
                )
            )
            .mappings()
            .one()
        )
        conn.execute(
            text(
                "UPDATE analytics_sourcing.agg_operational_kpis SET value = value + 1 WHERE id=:id"
            ),
            {"id": original["id"]},
        )
    mismatches = _oracle_mismatches(engine)
    assert len(mismatches) == 1 and "2026-01-02/OTD_RATE" in mismatches[0], mismatches
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE analytics_sourcing.agg_operational_kpis SET value=:v WHERE id=:id"),
            {"v": original["value"], "id": original["id"]},
        )
    assert _oracle_mismatches(engine) == []
