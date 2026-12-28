"""100,000-row qualification gate for SDD 003 (M3-D04.1).

Run separately from the default suite:

    uv run pytest tests/test_sourcing_analytics_qualification.py -m qualification

Records wall-clock refresh duration, BI view latency during the refresh, a
concurrent ingestion transaction, and the plans of the two most expensive
read statements. Evidence is transcribed into
`reports/docs/phases/m3/verification/003_refresh_qualification.md`.
"""

import json
import os
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import Engine, text
from support import analytics_cases

from app.modules.sourcing.analytics import (
    AnalyticsRefreshHandler,
    CuratedInputs,
    DocumentNumbers,
    PostgresAnalyticsStore,
)
from app.modules.sourcing.kpi import (
    DeliveryRow,
    KpiInputsSnapshot,
    PurchaseOrderRow,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
)
from app.modules.sourcing.kpi.types import ReconciliationStatus, ValidationStatus

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = [
    pytest.mark.qualification,
    requires_database,
    pytest.mark.usefixtures("clean_analytics_tables"),
]

CUTOFF = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
SUPPLIER_COUNT = 2_000
REQUISITION_COUNT = 18_000
QUOTE_COUNT = 25_000
PURCHASE_ORDER_COUNT = 25_000
DELIVERY_COUNT = 30_000
TOTAL_ROWS = (
    SUPPLIER_COUNT + REQUISITION_COUNT + QUOTE_COUNT + PURCHASE_ORDER_COUNT + DELIVERY_COUNT
)
DEFAULT_BUDGET_SECONDS = 240
TARGET_DURATION_SECONDS = 60
VIEW_LATENCY_TARGET_SECONDS = 2.0

VIEWS = (
    "v_dim_suppliers",
    "v_fact_requisitions",
    "v_fact_quotes",
    "v_fact_purchase_orders",
    "v_fact_deliveries",
    "v_operational_kpis",
    "v_supplier_performance",
    "v_sla_compliance",
    "v_operational_risks",
    "v_data_freshness",
)

ENTITY_TABLES = analytics_cases.ANALYTICS_TABLES


@pytest.fixture(autouse=True)
def clean_analytics_tables(sourcing_engine: Engine) -> None:
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE analytics_sourcing.report_narratives, "
                "analytics_sourcing.report_runs, "
                + ", ".join(f"analytics_sourcing.{table}" for table in ENTITY_TABLES)
            )
        )
        connection.execute(text("TRUNCATE TABLE sourcing.ingestion_runs CASCADE"))


def _id(prefix: int, index: int) -> str:
    return str(uuid.UUID(int=(prefix << 48) + index + 1))


def _spread(index: int, count: int) -> datetime:
    """Map an index onto a 2026 month bucket with a stable day of month."""
    month = 1 + (index * 12) // count
    day = 1 + (index * 27) // count
    return datetime(2026, month, day, tzinfo=UTC)


def _build_inputs() -> CuratedInputs:
    suppliers = [
        SupplierRow(
            id=_id(1, index),
            origin_source_id=analytics_cases.ORIGIN_SOURCE_ID,
            origin_external_record_id=f"SUP-{index}",
            name=f"Supplier {index}",
            country="ES" if index % 2 else "DE",
            category="IT" if index % 5 else "ELECTRONICS",
            validation_status=ValidationStatus.VALID,
            reconciliation_status=ReconciliationStatus.CONFIRMED,
        )
        for index in range(SUPPLIER_COUNT)
    ]

    quotations: list[QuoteRow] = []
    quote_numbers: dict[str, str | None] = {}
    quote_origins: dict[tuple[str, str], str] = {}
    for index in range(QUOTE_COUNT):
        quote_id = _id(3, index)
        requisition_index = index % REQUISITION_COUNT
        quoted_on = _spread(index, QUOTE_COUNT).date()
        quotations.append(
            QuoteRow(
                id=quote_id,
                supplier_id=_id(1, index % SUPPLIER_COUNT),
                requisition_id=_id(2, requisition_index),
                quoted_on=quoted_on,
                lead_time_days=5 + (index % 15),
                amount=Decimal("100.0000") + Decimal(index % 50),
                currency="EUR",
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        )
        quote_numbers[quote_id] = f"QUO-{index}"
        quote_origins[("quote", quote_id)] = analytics_cases.ORIGIN_SOURCE_ID

    requisitions: list[RequisitionRow] = []
    requisition_numbers: dict[str, str | None] = {}
    needed_by: dict[str, Any] = {}
    requisition_origins: dict[tuple[str, str], str] = {}
    for index in range(REQUISITION_COUNT):
        requisition_id = _id(2, index)
        requested_on = _spread(index, REQUISITION_COUNT).date()
        requisitions.append(
            RequisitionRow(
                id=requisition_id,
                supplier_id=_id(1, index % SUPPLIER_COUNT),
                requested_on=requested_on,
                status="OPEN" if index % 3 else "CLOSED",
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        )
        requisition_numbers[requisition_id] = f"REQ-{index}"
        needed_by[requisition_id] = requested_on + timedelta(days=21)
        requisition_origins[("requisition", requisition_id)] = analytics_cases.ORIGIN_SOURCE_ID

    purchase_orders: list[PurchaseOrderRow] = []
    purchase_order_numbers: dict[str, str | None] = {}
    purchase_order_origins: dict[tuple[str, str], str] = {}
    for index in range(PURCHASE_ORDER_COUNT):
        purchase_order_id = _id(4, index)
        ordered_on = _spread(index, PURCHASE_ORDER_COUNT).date() + timedelta(days=2)
        purchase_orders.append(
            PurchaseOrderRow(
                id=purchase_order_id,
                supplier_id=_id(1, index % SUPPLIER_COUNT),
                requisition_id=_id(2, index % REQUISITION_COUNT),
                ordered_on=ordered_on,
                committed_delivery_date=ordered_on + timedelta(days=10),
                status="OPEN" if index % 4 else "CLOSED",
                total_amount=Decimal("250.0000") + Decimal(index % 100),
                currency="EUR",
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        )
        purchase_order_numbers[purchase_order_id] = f"PO-{index}"
        purchase_order_origins[("purchase_order", purchase_order_id)] = (
            analytics_cases.ORIGIN_SOURCE_ID
        )

    deliveries: list[DeliveryRow] = []
    delivery_numbers: dict[str, str | None] = {}
    delivery_origins: dict[tuple[str, str], str] = {}
    for index in range(DELIVERY_COUNT):
        delivery_id = _id(5, index)
        purchase_order_index = index % PURCHASE_ORDER_COUNT
        ordered_on = _spread(purchase_order_index, PURCHASE_ORDER_COUNT).date() + timedelta(days=2)
        deliveries.append(
            DeliveryRow(
                id=delivery_id,
                purchase_order_id=_id(4, purchase_order_index),
                delivered_on=ordered_on + timedelta(days=8 + (index % 6)),
                validation_status=ValidationStatus.VALID,
                reconciliation_status=ReconciliationStatus.CONFIRMED,
            )
        )
        delivery_numbers[delivery_id] = f"DLV-{index}"
        delivery_origins[("delivery", delivery_id)] = analytics_cases.ORIGIN_SOURCE_ID

    origins = {
        ("supplier", supplier.id): analytics_cases.ORIGIN_SOURCE_ID for supplier in suppliers
    }
    origins.update(requisition_origins)
    origins.update(quote_origins)
    origins.update(purchase_order_origins)
    origins.update(delivery_origins)

    return CuratedInputs(
        snapshot=KpiInputsSnapshot(
            suppliers=suppliers,
            requisitions=requisitions,
            quotes=quotations,
            purchase_orders=purchase_orders,
            deliveries=deliveries,
        ),
        numbers=DocumentNumbers(
            requisitions=requisition_numbers,
            quotes=quote_numbers,
            purchase_orders=purchase_order_numbers,
            deliveries=delivery_numbers,
            needed_by=needed_by,
            origin_source_ids=origins,
        ),
        quarantined_records=[],
        warning_by_entity={},
        unresolved_by_entity={},
        ambiguous_by_entity={},
    )


def _handler(engine: Engine, inputs: CuratedInputs) -> AnalyticsRefreshHandler:
    return AnalyticsRefreshHandler(
        store=PostgresAnalyticsStore(engine),
        sla_catalog=analytics_cases.catalog(),
        read_inputs=lambda: inputs,
        budget_seconds=DEFAULT_BUDGET_SECONDS,
    )


def _claim() -> Any:
    return analytics_cases.claim(uuid.uuid4(), {"data_cutoff_at": CUTOFF.isoformat()})


def _time_view_reads(engine: Engine, *, running: threading.Event) -> dict[str, float]:
    """Measure each view read while the refresh transaction is still running."""
    latencies: dict[str, float] = {}
    while running.is_set():
        for view in VIEWS:
            started = time.perf_counter()
            with engine.connect() as connection:
                connection.execute(text(f"SELECT count(*) FROM analytics_sourcing.{view}"))
            elapsed = time.perf_counter() - started
            latencies[view] = max(latencies.get(view, 0.0), elapsed)
    return latencies


def _run_concurrent_ingestion(engine: Engine, *, running: threading.Event) -> dict[str, Any]:
    """Write one ingestion run in its own transaction while the refresh runs."""
    job_id = uuid.uuid4()
    ingestion_id = uuid.uuid4()
    overlapped = running.is_set()
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO platform.jobs (id, job_type, status, payload) "
                "VALUES (:id, 'sourcing.ingestion', 'RUNNING', '{}'::jsonb)"
            ),
            {"id": job_id},
        )
        connection.execute(
            text(
                "INSERT INTO sourcing.ingestion_runs "
                "(id, job_id, source_id, entity_types, idempotency_key, submitted_by, "
                "received_count, valid_count, quarantined_count, warning_count, "
                "duplicate_count, unresolved_count, warnings) "
                "VALUES (:id, :job, 'erp_master_data', ARRAY['supplier'], :key, "
                "'qualification', 1, 1, 0, 0, 0, 0, ARRAY[]::text[])"
            ),
            {"id": ingestion_id, "job": job_id, "key": f"qualification-{ingestion_id}"},
        )
    return {"job_id": str(job_id), "ingestion_id": str(ingestion_id), "overlapped": overlapped}


def _plan(engine: Engine, sql: str) -> list[str]:
    with engine.connect() as connection:
        rows = connection.execute(text(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) {sql}")).all()
    return [str(row[0]) for row in rows]


def test_100k_refresh_gate(sourcing_engine: Engine) -> None:
    """Generate 100k curated rows and hold the refresh to the D04.1 targets."""
    generation_started = time.perf_counter()
    inputs = _build_inputs()
    generation_seconds = time.perf_counter() - generation_started
    assert (
        sum(
            len(rows)
            for rows in (
                inputs.snapshot.suppliers,
                inputs.snapshot.requisitions,
                inputs.snapshot.quotes,
                inputs.snapshot.purchase_orders,
                inputs.snapshot.deliveries,
            )
        )
        == TOTAL_ROWS
    )

    handler = _handler(sourcing_engine, inputs)
    running = threading.Event()
    running.set()
    result: dict[str, Any] = {}
    errors: list[BaseException] = []

    def _refresh() -> None:
        try:
            result.update(handler(_claim()))
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)
        finally:
            running.clear()

    started = time.perf_counter()
    refresh_thread = threading.Thread(target=_refresh, name="analytics-refresh")
    refresh_thread.start()

    ingestion = _run_concurrent_ingestion(sourcing_engine, running=running)
    latencies = _time_view_reads(sourcing_engine, running=running)
    refresh_thread.join()
    duration = time.perf_counter() - started

    assert not errors, errors
    assert result["status"] == "SUCCEEDED"

    row_counts = result["row_counts"]
    assert row_counts["dim_suppliers"] == SUPPLIER_COUNT
    assert row_counts["fact_requisitions"] == REQUISITION_COUNT
    assert row_counts["fact_quotes"] == QUOTE_COUNT
    assert row_counts["fact_purchase_orders"] == PURCHASE_ORDER_COUNT
    assert row_counts["fact_deliveries"] == DELIVERY_COUNT

    assert latencies, "the refresh completed before any view could be read"
    slowest = max(latencies.items(), key=lambda item: item[1])
    assert slowest[1] <= VIEW_LATENCY_TARGET_SECONDS, slowest

    with sourcing_engine.connect() as connection:
        planning = connection.execute(
            text(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) "
                "SELECT kpi_code, period_kind, value FROM analytics_sourcing.v_operational_kpis "
                "WHERE supplier_id = :supplier"
            ),
            {"supplier": uuid.UUID(_id(1, 0))},
        ).all()
        planning_rows = [str(row[0]) for row in planning]

    plans = {
        "v_fact_deliveries": _plan(
            sourcing_engine,
            "SELECT count(*) FROM analytics_sourcing.v_fact_deliveries",
        ),
        "v_operational_kpis": _plan(
            sourcing_engine,
            "SELECT kpi_code, period_kind, value FROM analytics_sourcing.v_operational_kpis",
        ),
    }

    report = {
        "rows": TOTAL_ROWS,
        "generation_seconds": round(generation_seconds, 3),
        "refresh_seconds": round(duration, 3),
        "target_seconds": TARGET_DURATION_SECONDS,
        "budget_seconds": DEFAULT_BUDGET_SECONDS,
        "row_counts": row_counts,
        "view_latencies": {name: round(value, 4) for name, value in latencies.items()},
        "slowest_view": {"view": slowest[0], "seconds": round(slowest[1], 4)},
        "concurrent_ingestion": ingestion,
        "plans": plans,
        "supplier_kpi_plan": planning_rows,
    }
    print("QUALIFICATION_REPORT=" + json.dumps(report))

    # The spec's reopen condition is the 240 s budget and the 2 s read latency;
    # 60 s is the recorded target, not a gate that reopens M3-D04.1 on its own.
    assert duration <= DEFAULT_BUDGET_SECONDS, report
