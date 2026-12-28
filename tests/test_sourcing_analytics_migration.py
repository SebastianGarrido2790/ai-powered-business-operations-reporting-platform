"""PostgreSQL schema tests for the analytics migrations `0006` and `0007`."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"
MIGRATIONS_DIR = PROJECT_ROOT / "database" / "migrations"
REVISION_HEAD = "0012_sourcing_report_narratives"
REVISION_0005 = "0005_sourcing_analytics_attributes"

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database

EXPECTED_TABLES = {
    "agg_operational_kpis",
    "agg_operational_risks",
    "agg_sla_compliance",
    "agg_supplier_performance",
    "dim_suppliers",
    "fact_deliveries",
    "fact_purchase_orders",
    "fact_quotes",
    "fact_requisitions",
    "fact_quarantined_records",
    "report_narratives",
    "report_runs",
    "refresh_runs",
}

EXPECTED_VIEWS = {
    "v_anomaly_signals",
    "v_data_freshness",
    "v_dim_suppliers",
    "v_fact_deliveries",
    "v_fact_purchase_orders",
    "v_fact_quotes",
    "v_fact_requisitions",
    "v_operational_kpis",
    "v_operational_risks",
    "v_sla_compliance",
    "v_supplier_performance",
    "v_report_runs",
}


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


def _query(engine: Engine, sql: str) -> list[tuple[object, ...]]:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(sql)).all()]


def test_schema_object_inventory_matches_the_contract(engine: Engine) -> None:
    rows = _query(
        engine,
        "SELECT table_name, table_type FROM information_schema.tables "
        "WHERE table_schema = 'analytics_sourcing'",
    )
    tables = {str(name) for name, kind in rows if kind == "BASE TABLE"}
    views = {str(name) for name, kind in rows if kind == "VIEW"}

    assert tables == EXPECTED_TABLES
    assert views == EXPECTED_VIEWS


def test_columns_carry_the_approved_types(engine: Engine) -> None:
    def column(table: str, name: str) -> tuple[object, ...]:
        return _query(
            engine,
            "SELECT data_type, numeric_precision, numeric_scale, udt_name "
            "FROM information_schema.columns "
            f"WHERE table_schema = 'analytics_sourcing' AND table_name = '{table}' "
            f"AND column_name = '{name}'",
        )[0]

    assert column("refresh_runs", "row_counts")[3] == "jsonb"
    assert column("fact_quotes", "amount")[:3] == ("numeric", 18, 4)
    assert column("agg_operational_kpis", "evidence_entity_ids")[3] == "_uuid"
    assert column("fact_deliveries", "is_on_time")[0] == "boolean"
    assert column("dim_suppliers", "sla_coverage")[3] == "_text"
    assert column("fact_quotes", "validation_status")[0] == "character varying"
    assert column("dim_suppliers", "reconciliation_status")[0] == "character varying"
    assert column("refresh_runs", "reporting_inputs_complete")[0] == "boolean"


def test_named_constraints_and_expression_indexes_exist(engine: Engine) -> None:
    constraints = {
        str(row[0])
        for row in _query(
            engine,
            "SELECT c.conname FROM pg_constraint c "
            "JOIN pg_namespace n ON c.connamespace = n.oid "
            "WHERE n.nspname = 'analytics_sourcing'",
        )
    }
    assert {
        "pk_refresh_runs",
        "uq_refresh_runs_job_id",
        "ck_refresh_runs_status",
        "ck_agg_operational_kpis_period_kind",
        "ck_agg_sla_compliance_sla_status",
        "ck_fact_deliveries_sla_status",
        "ck_fact_deliveries_validation_status",
        "ck_dim_suppliers_reconciliation_status",
        "ck_report_runs_type",
        "ck_report_runs_period",
        "ck_fact_quarantined_records_entity_type",
    } <= constraints

    definitions = {
        str(row[0]): str(row[1])
        for row in _query(
            engine,
            "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'analytics_sourcing'",
        )
    }
    assert "COALESCE" in definitions["uq_agg_operational_kpis_grain"]
    assert "COALESCE" in definitions["uq_agg_supplier_performance_grain"]
    assert "UNIQUE" in definitions["uq_agg_sla_compliance_grain"]


def test_views_use_explicit_column_lists(engine: Engine) -> None:
    definitions = {
        str(row[0]): str(row[1])
        for row in _query(
            engine,
            "SELECT viewname, definition FROM pg_views WHERE schemaname = 'analytics_sourcing'",
        )
    }
    assert set(definitions) == EXPECTED_VIEWS
    for name, definition in definitions.items():
        assert "*" not in definition, f"{name} uses SELECT *"
        columns = _query(
            engine,
            "SELECT column_name FROM information_schema.columns "
            f"WHERE table_schema = 'analytics_sourcing' AND table_name = '{name}'",
        )
        assert columns, f"{name} exposes no columns"


def test_bi_role_is_nologin_and_reads_only_the_views(engine: Engine) -> None:
    role = _query(
        engine,
        "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole FROM pg_roles "
        "WHERE rolname = 'bopf_bi_reader'",
    )
    assert role == [(False, False, False, False)]

    for view in EXPECTED_VIEWS:
        allowed = _query(
            engine,
            f"SELECT has_table_privilege('bopf_bi_reader', 'analytics_sourcing.{view}', 'SELECT')",
        )[0][0]
        assert allowed is True, f"{view} is not readable"

    for table in EXPECTED_TABLES:
        allowed = _query(
            engine,
            f"SELECT has_table_privilege('bopf_bi_reader', 'analytics_sourcing.{table}', 'SELECT')",
        )[0][0]
        assert allowed is False, f"{table} leaked a base-table grant"

    quarantine_access = _query(
        engine,
        "SELECT has_table_privilege('bopf_bi_reader', "
        "'analytics_sourcing.fact_quarantined_records', 'SELECT')",
    )[0][0]
    assert quarantine_access is False

    for relation in ("sourcing.suppliers", "platform.jobs"):
        allowed = _query(
            engine,
            f"SELECT has_table_privilege('bopf_bi_reader', '{relation}', 'SELECT')",
        )[0][0]
        assert allowed is False

    create = _query(
        engine,
        "SELECT has_schema_privilege('bopf_bi_reader', 'analytics_sourcing', 'CREATE')",
    )[0][0]
    assert create is False


def test_downgrade_removes_the_schema_and_keeps_the_role(engine: Engine) -> None:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    config = _config(url)

    command.downgrade(config, REVISION_0005)

    schema = _query(
        engine,
        "SELECT schema_name FROM information_schema.schemata "
        "WHERE schema_name = 'analytics_sourcing'",
    )
    role = _query(engine, "SELECT 1 FROM pg_roles WHERE rolname = 'bopf_bi_reader'")
    assert schema == []
    assert role

    command.upgrade(config, "head")
    revision = _query(engine, "SELECT version_num FROM public.alembic_version")[0][0]
    restored = _query(
        engine,
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'analytics_sourcing' AND table_type = 'BASE TABLE'",
    )
    assert revision == REVISION_HEAD
    assert {str(row[0]) for row in restored} == EXPECTED_TABLES
