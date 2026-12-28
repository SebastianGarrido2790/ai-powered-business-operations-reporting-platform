"""PostgreSQL tests for migration 0011 (SDD 003 AC-01)."""

from __future__ import annotations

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
REVISION_0010 = "0010_platform_llm_executions"
REVISION_HEAD = "0012_sourcing_report_narratives"

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database


def _alembic_config(url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    import logging

    url = os.environ["BOPF_TEST_DATABASE_URL"]
    disabled_before = {
        name: logger.disabled
        for name, logger in logging.root.manager.loggerDict.items()
        if isinstance(logger, logging.Logger)
    }
    command.upgrade(_alembic_config(url), "head")
    db_engine = create_engine(url)
    try:
        yield db_engine
    finally:
        for name, was_disabled in disabled_before.items():
            logging.getLogger(name).disabled = was_disabled
        db_engine.dispose()


def _columns(engine: Engine, table: str) -> set[str]:
    with engine.connect() as connection:
        return {
            str(row[0])
            for row in connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='sourcing' AND table_name=:t"
                ),
                {"t": table},
            )
        }


def test_0011_tables_and_columns(engine: Engine) -> None:
    assert _columns(engine, "supplier_messages") == {
        "message_id",
        "source_id",
        "external_message_id",
        "content_sha256",
        "received_at",
        "sender_identifier",
        "subject",
        "body",
        "data_origin",
        "submitted_by",
        "correlation_id",
        "created_at",
    }
    assessment_cols = _columns(engine, "message_ai_assessments")
    assert {
        "assessment_id",
        "message_id",
        "job_id",
        "llm_execution_id",
        "intent",
        "review_status",
        "corrected_payload",
    } <= assessment_cols
    # Zero M6 exception-workflow columns (SDD 003 §3).
    assert not assessment_cols & {"assignee", "escalation", "exception_severity", "resolved_at"}
    assert not _columns(engine, "supplier_messages") & {"assignee", "escalation"}


def test_0011_downgrade_to_0010_and_reupgrade(engine: Engine) -> None:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    config = _alembic_config(url)
    try:
        command.downgrade(config, REVISION_0010)
        with engine.connect() as connection:
            tables = {
                str(row[0])
                for row in connection.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema='sourcing'"
                    )
                )
            }
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert "supplier_messages" not in tables
        assert "message_ai_assessments" not in tables
        assert "purchase_orders" in tables  # M2 tables untouched
        assert revision == REVISION_0010
    finally:
        command.upgrade(config, "head")
    with engine.connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert revision == REVISION_HEAD
