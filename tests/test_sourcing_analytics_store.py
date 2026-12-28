"""PostgreSQL tests for the analytics refresh store (SDD 003)."""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError

from app.modules.sourcing.analytics.store import (
    REFRESH_LOCK_KEY,
    PostgresAnalyticsStore,
    RefreshAlreadyRunning,
    RefreshAlreadySucceeded,
    RefreshLockUnavailable,
)

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database

_ANALYTICS_TABLES = (
    "agg_operational_risks",
    "agg_sla_compliance",
    "agg_supplier_performance",
    "agg_operational_kpis",
    "fact_deliveries",
    "fact_quarantined_records",
    "fact_purchase_orders",
    "fact_quotes",
    "fact_requisitions",
    "dim_suppliers",
    "refresh_runs",
)


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    project_root = Path(__file__).resolve().parent.parent
    config = Config(str(project_root / "alembic.ini"))
    config.set_main_option("script_location", str(project_root / "database" / "migrations"))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")
    database_engine = create_engine(url)
    try:
        yield database_engine
    finally:
        database_engine.dispose()


@pytest.fixture(autouse=True)
def clean_analytics_tables(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE analytics_sourcing.report_narratives, "
                "analytics_sourcing.report_runs, "
                + ", ".join(f"analytics_sourcing.{t}" for t in _ANALYTICS_TABLES)
            )
        )


def _store(engine: Engine) -> PostgresAnalyticsStore:
    return PostgresAnalyticsStore(engine)


def _start(store: PostgresAnalyticsStore, job_id: uuid.UUID, cutoff: datetime) -> uuid.UUID:
    return store.start_run(
        job_id=job_id,
        cutoff=cutoff,
        watermark=None,
        kpi_catalog_version="1.0.0",
        sla_catalog_version="1.0.0+abcdef123456",
        sla_config_hash="a" * 64,
    )


def _dim_row(run_id: uuid.UUID, cutoff: datetime, *, name: str = "Acme") -> dict[str, object]:
    return {
        "id": uuid.uuid4(),
        "refresh_run_id": run_id,
        "data_cutoff_at": cutoff,
        "name": name,
        "country": "US",
        "category": "IT",
        "origin_source_id": "supplier_feed",
        "origin_external_record_id": f"ext-{uuid.uuid4()}",
        "sla_coverage": [],
    }


def _count(engine: Engine, table: str) -> int:
    with engine.connect() as connection:
        return int(
            connection.execute(
                text(f"SELECT count(*) FROM analytics_sourcing.{table}")
            ).scalar_one()
        )


def test_start_and_finish_run_records_lineage(engine: Engine) -> None:
    store = _store(engine)
    job_id = uuid.uuid4()
    cutoff = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)

    assert store.find_succeeded(job_id) is None
    run_id = _start(store, job_id, cutoff)

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status, data_cutoff_at, kpi_catalog_version, sla_catalog_version "
                "FROM analytics_sourcing.refresh_runs WHERE refresh_run_id = :id"
            ),
            {"id": run_id},
        ).one()
    assert row == ("RUNNING", cutoff, "1.0.0", "1.0.0+abcdef123456")

    store.finish_run(run_id, status="SUCCEEDED", duration_ms=12, row_counts={"dim_suppliers": 1})
    summary = store.find_succeeded(job_id)

    assert summary is not None
    assert summary["refresh_run_id"] == str(run_id)
    assert summary["data_cutoff_at"] == cutoff.isoformat()
    assert summary["row_counts"] == {"dim_suppliers": 1}
    assert summary["duration_ms"] == 12


def test_duplicate_succeeded_job_is_not_rebuilt(engine: Engine) -> None:
    store = _store(engine)
    job_id = uuid.uuid4()
    run_id = _start(store, job_id, datetime(2026, 11, 29, tzinfo=UTC))
    store.finish_run(run_id, status="SUCCEEDED")

    with pytest.raises(RefreshAlreadySucceeded):
        _start(store, job_id, datetime(2026, 11, 30, tzinfo=UTC))

    assert _count(engine, "refresh_runs") == 1


def test_running_job_is_rejected_while_in_progress(engine: Engine) -> None:
    store = _store(engine)
    job_id = uuid.uuid4()
    _start(store, job_id, datetime(2026, 11, 29, tzinfo=UTC))

    with pytest.raises(RefreshAlreadyRunning):
        _start(store, job_id, datetime(2026, 11, 29, tzinfo=UTC))


def test_retry_reuses_a_failed_run_row(engine: Engine) -> None:
    store = _store(engine)
    job_id = uuid.uuid4()
    first = _start(store, job_id, datetime(2026, 11, 29, tzinfo=UTC))
    store.finish_run(first, status="FAILED", error_code="ANALYTICS_CONTRACT")

    second = _start(store, job_id, datetime(2026, 11, 30, tzinfo=UTC))

    assert second == first
    assert _count(engine, "refresh_runs") == 1
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status, error_code, completed_at FROM analytics_sourcing.refresh_runs "
                "WHERE refresh_run_id = :id"
            ),
            {"id": first},
        ).one()
    assert row == ("RUNNING", None, None)


def test_stale_running_runs_are_abandoned(engine: Engine) -> None:
    store = _store(engine)
    run_id = _start(store, uuid.uuid4(), datetime(2026, 11, 29, tzinfo=UTC))

    abandoned = store.abandon_stale_runs(
        threshold=timedelta(seconds=60),
        now=datetime.now(UTC) + timedelta(hours=1),
    )

    assert abandoned == 1
    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT status, error_code FROM analytics_sourcing.refresh_runs "
                "WHERE refresh_run_id = :id"
            ),
            {"id": run_id},
        ).one()
    assert row == ("ABANDONED", "ANALYTICS_REFRESH_ABANDONED")


def test_replace_snapshot_replaces_previous_rows(engine: Engine) -> None:
    store = _store(engine)
    cutoff_one = datetime(2026, 11, 29, tzinfo=UTC)
    run_one = _start(store, uuid.uuid4(), cutoff_one)
    first = _dim_row(run_one, cutoff_one, name="First")
    counts = store.replace_snapshot(run_one, cutoff_one, {"dim_suppliers": [first]})
    assert counts["dim_suppliers"] == 1

    cutoff_two = datetime(2026, 11, 30, tzinfo=UTC)
    run_two = _start(store, uuid.uuid4(), cutoff_two)
    second = _dim_row(run_two, cutoff_two, name="Second")
    store.replace_snapshot(run_two, cutoff_two, {"dim_suppliers": [second]})

    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT refresh_run_id, name FROM analytics_sourcing.dim_suppliers")
        ).all()
    assert [(row[0], row[1]) for row in rows] == [(run_two, "Second")]


def test_failed_replace_preserves_the_prior_snapshot(engine: Engine) -> None:
    store = _store(engine)
    cutoff = datetime(2026, 11, 29, tzinfo=UTC)
    run_one = _start(store, uuid.uuid4(), cutoff)
    store.replace_snapshot(run_one, cutoff, {"dim_suppliers": [_dim_row(run_one, cutoff)]})

    run_two = _start(store, uuid.uuid4(), cutoff)
    broken = _dim_row(run_two, cutoff)
    broken["origin_source_id"] = None

    with pytest.raises(IntegrityError):
        store.replace_snapshot(run_two, cutoff, {"dim_suppliers": [broken]})

    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT refresh_run_id FROM analytics_sourcing.dim_suppliers")
        ).all()
    assert [row[0] for row in rows] == [run_one]


def test_lock_contention_raises_without_touching_rows(engine: Engine) -> None:
    store = _store(engine)
    cutoff = datetime(2026, 11, 29, tzinfo=UTC)
    run_id = _start(store, uuid.uuid4(), cutoff)
    store.replace_snapshot(run_id, cutoff, {"dim_suppliers": [_dim_row(run_id, cutoff)]})

    with engine.connect() as holder:
        holder.execute(text("SELECT pg_advisory_lock(:key)"), {"key": REFRESH_LOCK_KEY})
        try:
            with pytest.raises(RefreshLockUnavailable):
                store.replace_snapshot(
                    run_id,
                    cutoff,
                    {"dim_suppliers": [_dim_row(run_id, cutoff, name="Blocked")]},
                )
        finally:
            holder.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": REFRESH_LOCK_KEY})

    with engine.connect() as connection:
        names = [
            row[0]
            for row in connection.execute(text("SELECT name FROM analytics_sourcing.dim_suppliers"))
        ]
    assert names == ["Acme"]


def test_read_cutoff_uses_a_timezone_aware_database_clock(engine: Engine) -> None:
    store = _store(engine)
    cutoff = store.read_cutoff()

    assert cutoff.tzinfo is not None
    assert abs((datetime.now(UTC) - cutoff).total_seconds()) < 60

    # The shared test database may already contain ingestion runs from earlier
    # tests; the watermark must reflect them without inventing a value.
    with engine.connect() as connection:
        has_successful_runs = bool(
            connection.execute(
                text("SELECT count(*) FROM sourcing.ingestion_runs WHERE outcome = 'SUCCEEDED'")
            ).scalar_one()
        )
    watermark = store.read_watermark()
    if has_successful_runs:
        assert watermark is not None
        assert watermark.tzinfo is not None
    else:
        assert watermark is None
