"""PostgreSQL schema, view, grants, and reversibility tests for migration `0009`.

Governed by:
- SDD 003 FR-AP-01..07; AC-01..AC-04.
- Plan 1.1/1.4: exact D-03 columns, checks, natural-key uniqueness,
  explicit-column BI view, view-only role access, and reversible migration.
- INV-015: migration owns schema; no startup DDL.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"
MIGRATIONS_DIR = PROJECT_ROOT / "database" / "migrations"
REVISION_HEAD = "0012_sourcing_report_narratives"
REVISION_0008 = "0008_report_validation_correlation"
BI_ROLE = "bopf_bi_reader"

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database

EXPECTED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("signal_id", "uuid", "NO"),
    ("use_case", "character varying", "NO"),
    ("entity_type", "character varying", "NO"),
    ("entity_id", "uuid", "NO"),
    ("supplier_id", "uuid", "NO"),
    ("detection_period", "date", "NO"),
    ("detected_at", "timestamp with time zone", "NO"),
    ("classification", "character varying", "NO"),
    ("severity", "character varying", "NO"),
    ("deviation_value", "numeric", "YES"),
    ("baseline_value", "numeric", "YES"),
    ("baseline_basis", "character varying", "YES"),
    ("detection_method", "character varying", "NO"),
    ("detection_version", "character varying", "NO"),
    ("evidence", "jsonb", "NO"),
    ("suppressed", "boolean", "NO"),
)

EXPECTED_CONSTRAINTS = {
    "pk_anomaly_signals",
    "uq_anomaly_signals_natural_key",
    "ck_anomaly_signals_use_case",
    "ck_anomaly_signals_entity_type",
    "ck_anomaly_signals_use_case_entity_type",
    "ck_anomaly_signals_classification",
    "ck_anomaly_signals_severity",
    "ck_anomaly_signals_baseline_basis",
    "ck_anomaly_signals_detection_period_first_day",
    "ck_anomaly_signals_detection_method",
    "ck_anomaly_signals_detection_version",
    "ck_anomaly_signals_evidence_object",
}

EXPECTED_INDEXES = {
    "pk_anomaly_signals",
    "uq_anomaly_signals_natural_key",
    "ix_anomaly_signals_period_order",
    "ix_anomaly_signals_supplier_period",
    "ix_anomaly_signals_severity_classification",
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


@pytest.fixture(autouse=True)
def clean_anomaly_signals(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM sourcing.anomaly_signals"))


def _query(engine: Engine, sql: str, params: dict[str, Any] | None = None) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(sql), params or {}).all()]


def _valid_signal(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "use_case": "price_deviation",
        "entity_type": "purchase_order",
        "entity_id": uuid.uuid4(),
        "supplier_id": uuid.uuid4(),
        "detection_period": date(2026, 1, 1),
        "classification": "ANOMALY",
        "severity": "HIGH",
        "deviation_value": Decimal("1.2000"),
        "baseline_value": Decimal("0.2000"),
        "baseline_basis": "supplier",
        "detection_method": "deterministic",
        "detection_version": "1.0.0+1.0.0+abcdef123456",
        "evidence": {"job_id": str(uuid.uuid4())},
    }
    row.update(overrides)
    return row


def _insert_signal(engine: Engine, row: dict[str, Any]) -> uuid.UUID:
    with engine.begin() as connection:
        signal_id = connection.execute(
            text(
                "INSERT INTO sourcing.anomaly_signals "
                "(use_case, entity_type, entity_id, supplier_id, detection_period, "
                "classification, severity, deviation_value, baseline_value, "
                "baseline_basis, detection_method, detection_version, evidence) "
                "VALUES (:use_case, :entity_type, :entity_id, :supplier_id, "
                ":detection_period, :classification, :severity, :deviation_value, "
                ":baseline_value, :baseline_basis, :detection_method, "
                ":detection_version, CAST(:evidence AS jsonb)) "
                "RETURNING signal_id"
            ),
            {**row, "evidence": _json(row["evidence"])},
        ).scalar_one()
    return signal_id  # type: ignore[no-any-return]


def _json(value: Any) -> str:
    import json

    return json.dumps(value)


def test_table_columns_types_and_defaults_match_the_contract(engine: Engine) -> None:
    rows = _query(
        engine,
        "SELECT column_name, data_type, is_nullable, column_default, "
        "numeric_precision, numeric_scale "
        "FROM information_schema.columns "
        "WHERE table_schema = 'sourcing' AND table_name = 'anomaly_signals' "
        "ORDER BY ordinal_position",
    )
    assert [(str(name), str(kind), str(nullable)) for name, kind, nullable, *_ in rows] == list(
        EXPECTED_COLUMNS
    )
    defaults = {str(row[0]): row[3] for row in rows}
    assert "gen_random_uuid()" in str(defaults["signal_id"])
    assert "now()" in str(defaults["detected_at"])
    assert str(defaults["suppressed"]).strip().lower() == "false"
    numeric = {str(row[0]): (row[4], row[5]) for row in rows}
    assert numeric["deviation_value"] == (18, 4)
    assert numeric["baseline_value"] == (18, 4)


def test_named_constraints_create_the_exact_unique_and_check_set(engine: Engine) -> None:
    rows = _query(
        engine,
        "SELECT c.conname FROM pg_constraint c "
        "JOIN pg_class t ON c.conrelid = t.oid "
        "JOIN pg_namespace n ON t.relnamespace = n.oid "
        "WHERE n.nspname = 'sourcing' AND t.relname = 'anomaly_signals'",
    )
    assert {str(row[0]) for row in rows} == EXPECTED_CONSTRAINTS


def test_defaults_and_natural_key_uniqueness_allow_method_coexistence(engine: Engine) -> None:
    first = _valid_signal()
    first_id = _insert_signal(engine, first)

    saved = _query(
        engine,
        "SELECT signal_id, detected_at, suppressed FROM sourcing.anomaly_signals "
        "WHERE signal_id = :id",
        {"id": first_id},
    )[0]
    assert saved[0] == first_id
    assert isinstance(saved[1], datetime)
    assert saved[1].tzinfo is not None
    assert saved[2] is False

    with pytest.raises(IntegrityError):
        _insert_signal(engine, first)

    second_id = _insert_signal(engine, {**first, "detection_method": "alternate"})
    assert second_id != first_id
    assert _query(engine, "SELECT count(*) FROM sourcing.anomaly_signals") == [(2,)]


@pytest.mark.parametrize(
    "overrides",
    [
        {"use_case": "other"},
        {"entity_type": "supplier"},
        {"use_case": "price_deviation", "entity_type": "quote"},
        {"use_case": "lead_time", "entity_type": "purchase_order"},
        {"use_case": "response_time", "entity_type": "delivery"},
        {"classification": "MAYBE"},
        {"severity": "CRITICAL"},
        {"baseline_basis": "global_other"},
        {"detection_period": date(2026, 1, 2)},
        {"detection_method": "   "},
        {"detection_version": "\t"},
        {"evidence": ["not", "an", "object"]},
        {"supplier_id": None},
        {"detection_period": None},
    ],
)
def test_invalid_rows_are_rejected_by_database_checks(
    engine: Engine, overrides: dict[str, Any]
) -> None:
    with pytest.raises(IntegrityError):
        _insert_signal(engine, _valid_signal(**overrides))
    assert _query(engine, "SELECT count(*) FROM sourcing.anomaly_signals") == [(0,)]


def test_approved_indexes_exist_with_ordering_support(engine: Engine) -> None:
    rows = _query(
        engine,
        "SELECT indexname, indexdef FROM pg_indexes "
        "WHERE schemaname = 'sourcing' AND tablename = 'anomaly_signals'",
    )
    indexes = {str(name): str(definition) for name, definition in rows}
    assert set(indexes) == EXPECTED_INDEXES
    assert "detection_period DESC" in indexes["ix_anomaly_signals_period_order"]
    assert "use_case" in indexes["ix_anomaly_signals_period_order"]
    assert "supplier_id" in indexes["ix_anomaly_signals_supplier_period"]
    assert "severity" in indexes["ix_anomaly_signals_severity_classification"]


def test_bi_view_columns_grants_and_read_only_boundaries(engine: Engine) -> None:
    view_columns = _query(
        engine,
        "SELECT column_name, data_type, is_nullable "
        "FROM information_schema.columns "
        "WHERE table_schema = 'analytics_sourcing' AND table_name = 'v_anomaly_signals' "
        "ORDER BY ordinal_position",
    )
    assert [(str(name), str(kind)) for name, kind, _nullable in view_columns] == [
        (name, kind) for name, kind, _nullable in EXPECTED_COLUMNS
    ]

    definition = _query(
        engine,
        "SELECT definition FROM pg_views "
        "WHERE schemaname = 'analytics_sourcing' AND viewname = 'v_anomaly_signals'",
    )[0][0]
    assert "*" not in str(definition)

    privileges = _query(
        engine,
        "SELECT "
        "has_table_privilege('bopf_bi_reader', 'analytics_sourcing.v_anomaly_signals', 'SELECT'), "
        "has_table_privilege('bopf_bi_reader', 'analytics_sourcing.v_anomaly_signals', 'INSERT'), "
        "has_table_privilege('bopf_bi_reader', 'analytics_sourcing.v_anomaly_signals', 'UPDATE'), "
        "has_table_privilege('bopf_bi_reader', 'analytics_sourcing.v_anomaly_signals', 'DELETE'), "
        "has_table_privilege('bopf_bi_reader', 'sourcing.anomaly_signals', 'SELECT'), "
        "has_schema_privilege('bopf_bi_reader', 'sourcing', 'USAGE')",
    )[0]
    assert privileges == (True, False, False, False, False, False)

    _insert_signal(engine, _valid_signal())
    with engine.begin() as connection:
        connection.execute(text(f"SET LOCAL ROLE {BI_ROLE}"))
        count = connection.execute(
            text("SELECT count(*) FROM analytics_sourcing.v_anomaly_signals")
        ).scalar_one()
    assert count == 1

    with pytest.raises(Exception) as denied:
        with engine.begin() as connection:
            connection.execute(text(f"SET LOCAL ROLE {BI_ROLE}"))
            connection.execute(text("SELECT count(*) FROM sourcing.anomaly_signals"))
    assert "permission denied" in str(denied.value).lower()


def test_downgrade_reverses_cleanly_without_altering_prior_objects(engine: Engine) -> None:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    config = _config(url)

    prior_views = _query(
        engine,
        "SELECT viewname, definition FROM pg_views "
        "WHERE schemaname = 'analytics_sourcing' AND viewname <> 'v_anomaly_signals' "
        "ORDER BY viewname",
    )
    prior_tables = _query(
        engine,
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = 'sourcing' "
        "AND table_name NOT IN ('anomaly_signals', 'supplier_messages', "
        "'message_ai_assessments', 'report_narratives') "
        "ORDER BY table_name",
    )
    prior_columns = _query(
        engine,
        "SELECT table_name, column_name, data_type FROM information_schema.columns "
        "WHERE table_schema = 'sourcing' "
        "AND table_name NOT IN ('anomaly_signals', 'supplier_messages', "
        "'message_ai_assessments', 'report_narratives') "
        "ORDER BY table_name, ordinal_position",
    )

    try:
        command.downgrade(config, REVISION_0008)

        revision = _query(engine, "SELECT version_num FROM public.alembic_version")[0][0]
        assert revision == REVISION_0008
        assert (
            _query(
                engine,
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'sourcing' AND table_name = 'anomaly_signals'",
            )
            == []
        )
        assert (
            _query(
                engine,
                "SELECT viewname FROM pg_views "
                "WHERE schemaname = 'analytics_sourcing' AND viewname = 'v_anomaly_signals'",
            )
            == []
        )
        assert (
            _query(
                engine,
                "SELECT viewname, definition FROM pg_views "
                "WHERE schemaname = 'analytics_sourcing' "
                "AND viewname <> 'v_anomaly_signals' ORDER BY viewname",
            )
            == prior_views
        )
        assert (
            _query(
                engine,
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'sourcing' "
                "AND table_name NOT IN ('supplier_messages', 'message_ai_assessments', "
                "'report_narratives') "
                "ORDER BY table_name",
            )
            == prior_tables
        )
    finally:
        command.upgrade(config, "head")

    assert _query(engine, "SELECT version_num FROM public.alembic_version")[0][0] == REVISION_HEAD
    restored_columns = _query(
        engine,
        "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
        "WHERE table_schema = 'sourcing' AND table_name = 'anomaly_signals' "
        "ORDER BY ordinal_position",
    )
    assert [
        (str(name), str(kind), str(nullable)) for name, kind, nullable in restored_columns
    ] == list(EXPECTED_COLUMNS)
    assert _query(
        engine,
        "SELECT viewname FROM pg_views "
        "WHERE schemaname = 'analytics_sourcing' AND viewname = 'v_anomaly_signals'",
    ) == [("v_anomaly_signals",)]
    assert (
        _query(
            engine,
            "SELECT viewname, definition FROM pg_views "
            "WHERE schemaname = 'analytics_sourcing' "
            "AND viewname <> 'v_anomaly_signals' ORDER BY viewname",
        )
        == prior_views
    )
    assert (
        _query(
            engine,
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = 'sourcing' "
            "AND table_name NOT IN "
            "('anomaly_signals', 'supplier_messages', "
            "'message_ai_assessments', 'report_narratives') "
            "ORDER BY table_name, ordinal_position",
        )
        == prior_columns
    )
