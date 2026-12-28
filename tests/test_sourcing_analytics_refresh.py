"""PostgreSQL tests for the `sourcing.analytics_refresh` handler (SDD 003)."""

import os
import uuid
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, text
from support import analytics_cases
from support.kpi_cases import empty_catalog

from app.modules.sourcing.analytics import PostgresAnalyticsStore
from app.modules.sourcing.kpi import KpiInputsSnapshot
from app.workers.dispatcher import PermanentJobError, TransientJobError

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = [
    requires_database,
    pytest.mark.usefixtures("clean_analytics_tables"),
]


@pytest.fixture(autouse=True)
def clean_analytics_tables(sourcing_engine: Engine) -> None:
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE analytics_sourcing.report_narratives, "
                "analytics_sourcing.report_runs, "
                + ", ".join(
                    f"analytics_sourcing.{table}" for table in analytics_cases.ANALYTICS_TABLES
                )
            )
        )


def _run(engine: Engine, job_id: uuid.UUID) -> dict[str, object]:
    return analytics_cases.handler(engine)(analytics_cases.claim(job_id))


def _row(engine: Engine, sql: str) -> list[tuple[object, ...]]:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(sql)).all()]


def test_refresh_succeeds_and_stamps_one_cutoff_and_run(sourcing_engine: Engine) -> None:
    summary = _run(sourcing_engine, uuid.uuid4())

    assert summary["status"] == "SUCCEEDED"
    run_id = uuid.UUID(str(summary["refresh_run_id"]))

    for table in analytics_cases.ANALYTICS_TABLES[:-1]:
        rows = _row(
            sourcing_engine,
            f"SELECT DISTINCT refresh_run_id FROM analytics_sourcing.{table}",
        )
        assert rows, f"{table} is empty"
        assert {row[0] for row in rows} == {run_id}

    lifecycle = _row(
        sourcing_engine,
        "SELECT status, kpi_catalog_version, sla_catalog_version, sla_config_hash "
        "FROM analytics_sourcing.refresh_runs",
    )
    assert lifecycle[0][0] == "SUCCEEDED"
    assert lifecycle[0][1] == "1.0.0"
    assert str(lifecycle[0][2]).startswith("1.0.0+")


def test_redelivered_claim_does_not_rebuild(sourcing_engine: Engine) -> None:
    handler = analytics_cases.handler(sourcing_engine)
    job_id = uuid.uuid4()

    first = handler(analytics_cases.claim(job_id))
    second = handler(analytics_cases.claim(job_id))

    assert first == second
    assert _row(sourcing_engine, "SELECT count(*) FROM analytics_sourcing.refresh_runs") == [(1,)]


def test_zero_row_input_still_succeeds(sourcing_engine: Engine) -> None:
    empty = KpiInputsSnapshot(
        suppliers=[], requisitions=[], quotes=[], purchase_orders=[], deliveries=[]
    )
    handler = analytics_cases.handler(
        sourcing_engine,
        inputs_override=analytics_cases.inputs(empty),
        catalog_override=empty_catalog(),
        use_default_catalog=False,
    )

    summary = handler(analytics_cases.claim(uuid.uuid4()))

    assert summary["status"] == "SUCCEEDED"
    assert _row(sourcing_engine, "SELECT count(*) FROM analytics_sourcing.dim_suppliers") == [(0,)]
    assert _row(
        sourcing_engine, "SELECT count(*) FROM analytics_sourcing.agg_operational_risks"
    ) == [(1,)]


def test_contract_failure_retains_the_prior_snapshot(sourcing_engine: Engine) -> None:
    first = _run(sourcing_engine, uuid.uuid4())
    prior_run = uuid.UUID(str(first["refresh_run_id"]))

    current = analytics_cases.snapshot()
    broken = replace(
        current,
        suppliers=[replace(current.suppliers[0], id="not-a-uuid")],
    )
    with pytest.raises(PermanentJobError):
        analytics_cases.handler(sourcing_engine, inputs_override=analytics_cases.inputs(broken))(
            analytics_cases.claim(uuid.uuid4())
        )

    retained = _row(
        sourcing_engine,
        "SELECT DISTINCT refresh_run_id FROM analytics_sourcing.dim_suppliers",
    )
    assert {row[0] for row in retained} == {prior_run}
    failed = _row(
        sourcing_engine,
        "SELECT status, error_code FROM analytics_sourcing.refresh_runs WHERE status = 'FAILED'",
    )
    assert failed == [("FAILED", "ANALYTICS_CONTRACT")]


def test_budget_overrun_is_transient_and_records_failed(sourcing_engine: Engine) -> None:
    handler = analytics_cases.handler(sourcing_engine, budget_seconds=0)

    with pytest.raises(TransientJobError):
        handler(analytics_cases.claim(uuid.uuid4()))

    failed = _row(
        sourcing_engine,
        "SELECT status, error_code FROM analytics_sourcing.refresh_runs",
    )
    assert failed == [("FAILED", "ANALYTICS_BUDGET_EXCEEDED")]


@pytest.mark.parametrize(
    "payload",
    [
        {"data_cutoff_at": "2026-01-31T00:00:00"},
        {"data_cutoff_at": "not-a-timestamp"},
        {"data_cutoff_at": 42},
    ],
)
def test_invalid_cutoff_payload_is_permanent(
    sourcing_engine: Engine, payload: dict[str, object]
) -> None:
    handler = analytics_cases.handler(sourcing_engine)
    with pytest.raises(PermanentJobError):
        handler(analytics_cases.claim(uuid.uuid4(), payload))

    assert _row(sourcing_engine, "SELECT count(*) FROM analytics_sourcing.refresh_runs") == [(0,)]


def test_iso_payload_cutoff_is_honored(sourcing_engine: Engine) -> None:
    cutoff = "2026-01-31T23:59:00+00:00"
    handler = analytics_cases.handler(sourcing_engine)

    summary = handler(analytics_cases.claim(uuid.uuid4(), {"data_cutoff_at": cutoff}))

    run = _row(sourcing_engine, "SELECT data_cutoff_at FROM analytics_sourcing.refresh_runs")
    assert str(run[0][0]).startswith("2026-01-31 23:59:00")
    assert summary["status"] == "SUCCEEDED"


def test_missing_sla_catalog_is_permanent(sourcing_engine: Engine) -> None:
    handler = analytics_cases.handler(sourcing_engine, use_default_catalog=False)
    with pytest.raises(PermanentJobError):
        handler(analytics_cases.claim(uuid.uuid4()))

    assert _row(sourcing_engine, "SELECT count(*) FROM analytics_sourcing.refresh_runs") == [(0,)]


def test_stale_running_run_is_abandoned(sourcing_engine: Engine) -> None:
    store = PostgresAnalyticsStore(sourcing_engine)
    stale_run = store.start_run(
        job_id=uuid.uuid4(),
        cutoff=datetime(2026, 1, 31, tzinfo=UTC),
        watermark=None,
        kpi_catalog_version="1.0.0",
        sla_catalog_version="1.0.0+000000000000",
        sla_config_hash="0" * 64,
    )
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE analytics_sourcing.refresh_runs "
                "SET started_at = now() - interval '1 hour' "
                "WHERE refresh_run_id = :id"
            ),
            {"id": stale_run},
        )

    _run(sourcing_engine, uuid.uuid4())

    abandoned = _row(
        sourcing_engine,
        "SELECT status, error_code FROM analytics_sourcing.refresh_runs "
        f"WHERE refresh_run_id = '{stale_run}'",
    )
    assert abandoned == [("ABANDONED", "ANALYTICS_REFRESH_ABANDONED")]
