"""PostgreSQL contract tests for the Sourcing reporting migrations."""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"
MIGRATIONS_DIR = PROJECT_ROOT / "database" / "migrations"

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database

REPORT_VIEW_COLUMNS = (
    "id",
    "report_type",
    "period_start",
    "period_end",
    "supplier_id",
    "data_cutoff_at",
    "analytics_refresh_run_id",
    "revision_number",
    "kpi_catalog_version",
    "sla_catalog_version",
    "kpi_snapshot",
    "risk_summary",
    "evidence_refs",
    "publication_status",
    "validated_at",
    "completed_at",
)


def _config(url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", url)
    return config


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    command.upgrade(_config(url), "head")
    database_engine = create_engine(url)
    try:
        yield database_engine
    finally:
        database_engine.dispose()


def _query(
    engine: Engine, sql: str, params: dict[str, object] | None = None
) -> list[tuple[object, ...]]:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(sql), params or {}).all()]


def test_0007_adds_report_scope_and_consistent_analytics_inputs(engine: Engine) -> None:
    report_columns = {
        str(row[0]): (str(row[1]), str(row[2]))
        for row in _query(
            engine,
            "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'analytics_sourcing' AND table_name = 'report_runs'",
        )
    }
    assert report_columns["supplier_id"] == ("uuid", "YES")
    assert report_columns["analytics_refresh_run_id"] == ("uuid", "NO")

    for table in (
        "dim_suppliers",
        "fact_requisitions",
        "fact_quotes",
        "fact_purchase_orders",
        "fact_deliveries",
    ):
        assert _query(
            engine,
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'analytics_sourcing' AND table_name = :table "
            "AND column_name = 'validation_status'",
            {"table": table},
        ) == [("YES",)]

    assert _query(
        engine,
        "SELECT column_default FROM information_schema.columns "
        "WHERE table_schema = 'analytics_sourcing' AND table_name = 'refresh_runs' "
        "AND column_name = 'reporting_inputs_complete'",
    ) == [("false",)]
    quarantine_columns = {
        str(row[0])
        for row in _query(
            engine,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'analytics_sourcing' "
            "AND table_name = 'fact_quarantined_records'",
        )
    }
    assert quarantine_columns == {
        "source_record_id",
        "refresh_run_id",
        "data_cutoff_at",
        "entity_type",
        "received_at",
    }


def test_report_view_has_an_explicit_column_list_and_masks_drafts(engine: Engine) -> None:
    columns = tuple(
        str(row[0])
        for row in _query(
            engine,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'analytics_sourcing' AND table_name = 'v_report_runs' "
            "ORDER BY ordinal_position",
        )
    )
    assert columns == REPORT_VIEW_COLUMNS
    definition = str(
        _query(
            engine,
            "SELECT definition FROM pg_views "
            "WHERE schemaname = 'analytics_sourcing' AND viewname = 'v_report_runs'",
        )[0][0]
    )
    assert "*" not in definition
    assert "publication_status)::text <> 'DRAFT'::text" in definition


def test_bi_role_can_read_published_reports_but_not_report_base_tables(engine: Engine) -> None:
    refresh_id = uuid.uuid4()
    report_id = uuid.uuid4()
    job_id = uuid.uuid4()
    cutoff = datetime(2026, 1, 31, 23, 59, tzinfo=UTC)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO analytics_sourcing.refresh_runs "
                "(refresh_run_id, job_id, status, data_cutoff_at, kpi_catalog_version, "
                "sla_catalog_version, sla_config_hash, started_at, completed_at, "
                "reporting_inputs_complete) "
                "VALUES (:id, :job, 'SUCCEEDED', :cutoff, '1.0.0', '1.0.0+x', :hash, "
                ":started, :completed, true)"
            ),
            {
                "id": refresh_id,
                "job": uuid.uuid4(),
                "cutoff": cutoff,
                "hash": "a" * 64,
                "started": cutoff,
                "completed": cutoff,
            },
        )
        connection.execute(
            text(
                "INSERT INTO analytics_sourcing.report_runs "
                "(id, job_id, report_type, period_start, period_end, supplier_id, "
                "data_cutoff_at, analytics_refresh_run_id, revision_number, idempotency_key, "
                "submitted_by, kpi_catalog_version, sla_catalog_version, kpi_snapshot, "
                "risk_summary, evidence_refs, generation_status, publication_status, "
                "started_at, completed_at) "
                "VALUES (:id, :job, 'daily_operational_digest', DATE '2026-01-31', "
                "DATE '2026-01-31', NULL, :cutoff, :refresh, 1, :idempotency_key, "
                "'migration-test', '1.0.0', '1.0.0+x', '{}'::jsonb, '{}'::jsonb, "
                "'{}'::jsonb, 'COMPLETED', 'PUBLISHED', :started, :completed)"
            ),
            {
                "id": report_id,
                "job": job_id,
                "idempotency_key": f"migration-check-{report_id}",
                "cutoff": cutoff,
                "refresh": refresh_id,
                "started": cutoff,
                "completed": cutoff,
            },
        )

    with engine.begin() as connection:
        connection.execute(text("SET LOCAL ROLE bopf_bi_reader"))
        assert (
            connection.execute(
                text("SELECT id FROM analytics_sourcing.v_report_runs WHERE id = :id"),
                {"id": report_id},
            ).scalar_one()
            == report_id
        )

    for relation in (
        "analytics_sourcing.report_runs",
        "analytics_sourcing.fact_quarantined_records",
        "analytics_sourcing.refresh_runs",
    ):
        assert _query(
            engine,
            "SELECT has_table_privilege('bopf_bi_reader', :relation, 'SELECT')",
            {"relation": relation},
        ) == [(False,)]


def test_0007_downgrade_restores_stage3_views_and_upgrade_roundtrips(engine: Engine) -> None:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    config = _config(url)
    try:
        command.downgrade(config, "0006_analytics_sourcing_schema")
        assert _query(
            engine,
            "SELECT version_num FROM public.alembic_version",
        ) == [("0006_analytics_sourcing_schema",)]
        assert (
            _query(
                engine,
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'analytics_sourcing' AND table_name = 'fact_quotes' "
                "AND column_name = 'validation_status'",
            )
            == []
        )
        assert (
            _query(
                engine,
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'analytics_sourcing' AND table_name = 'v_report_runs'",
            )
            == []
        )
        command.upgrade(config, "head")
    finally:
        command.upgrade(config, "head")


def test_0008_validation_correlation_roundtrips(engine: Engine) -> None:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    config = _config(url)
    column = _query(
        engine,
        "SELECT data_type, is_nullable FROM information_schema.columns "
        "WHERE table_schema = 'analytics_sourcing' AND table_name = 'report_runs' "
        "AND column_name = 'validation_correlation_id'",
    )
    assert column == [("character varying", "YES")]

    triggers = _query(
        engine,
        "SELECT tgname FROM pg_trigger "
        "WHERE tgrelid = 'analytics_sourcing.report_runs'::regclass "
        "AND NOT tgisinternal ORDER BY tgname",
    )
    assert ("trg_report_runs_validation_audit_immutable",) in triggers

    try:
        command.downgrade(config, "0007_sourcing_reports")
        assert (
            _query(
                engine,
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'analytics_sourcing' AND table_name = 'report_runs' "
                "AND column_name = 'validation_correlation_id'",
            )
            == []
        )
        command.upgrade(config, "head")
    finally:
        command.upgrade(config, "head")
