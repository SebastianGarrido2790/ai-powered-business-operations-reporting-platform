"""PostgreSQL tests for migration 0010 / platform.llm_executions (SDD 001)."""

from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError

from app.core.llm.store import LlmExecutionStore
from app.core.llm.types import LlmExecutionRecord

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"
MIGRATIONS_DIR = PROJECT_ROOT / "database" / "migrations"
REVISION_0009 = "0009_sourcing_anomaly_signals"
REVISION_HEAD = "0012_sourcing_report_narratives"
EXPECTED_COLUMNS = {
    "execution_id",
    "provider",
    "model_id",
    "task_name",
    "module_id",
    "job_id",
    "correlation_id",
    "prompt_version",
    "schema_version",
    "pricing_version",
    "input_tokens",
    "output_tokens",
    "estimated_cost_usd",
    "latency_ms",
    "outcome",
    "error_code",
    "created_at",
}

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database


def _alembic_config(url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", url)
    # Alembic's fileConfig disables existing loggers, which would silence
    # structlog output in later tests (e.g. test_correlation). Skip it.
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    # Alembic's env.py runs logging.fileConfig, which disables existing
    # loggers; restore them so later logging tests (test_correlation) emit.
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
            logger = logging.getLogger(name)
            logger.disabled = was_disabled
        db_engine.dispose()


def _record(store: LlmExecutionStore, **overrides: object) -> uuid.UUID:
    values: dict[str, object] = {
        "provider": "fake",
        "model_id": "fake-model",
        "task_name": "classify",
        "module_id": "sourcing",
        "prompt_version": "comm-v1",
        "schema_version": "1.0.0",
        "outcome": "SUCCEEDED",
        "latency_ms": 12,
        "input_tokens": 10,
        "output_tokens": 5,
    }
    values.update(overrides)
    return store.record(LlmExecutionRecord(**values))  # type: ignore[arg-type]


def test_0010_schema_columns_and_no_payload_columns(engine: Engine) -> None:
    with engine.connect() as connection:
        columns = {
            str(row[0])
            for row in connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='platform' AND table_name='llm_executions'"
                )
            )
        }
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert columns == EXPECTED_COLUMNS
    assert revision == REVISION_HEAD
    forbidden = {
        "prompt",
        "system_prompt",
        "user_data",
        "message_body",
        "completion",
        "response_text",
        "api_key",
        "secret",
    }
    assert not columns & forbidden


def test_store_records_rows_with_and_without_job(engine: Engine) -> None:
    store = LlmExecutionStore(engine)
    job_id = uuid.uuid4()
    execution_ids: list[uuid.UUID] = []
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO platform.jobs (id, job_type, payload) "
                    "VALUES (:id, 'sourcing.message_processing', '{}'::jsonb)"
                ),
                {"id": str(job_id)},
            )
        execution_ids.append(_record(store))
        execution_ids.append(_record(store, job_id=job_id, outcome="FAILED", error_code="timeout"))
        with engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT outcome, error_code FROM platform.llm_executions "
                    "WHERE execution_id = ANY(:ids) ORDER BY created_at, execution_id"
                ),
                {"ids": [str(i) for i in execution_ids]},
            ).all()
        assert {tuple(row) for row in rows} == {
            ("SUCCEEDED", None),
            ("FAILED", "timeout"),
        }
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM platform.llm_executions WHERE execution_id = ANY(:ids)"),
                {"ids": [str(i) for i in execution_ids]},
            )
            connection.execute(
                text("DELETE FROM platform.jobs WHERE id = :id"), {"id": str(job_id)}
            )


def test_blank_provider_violates_check_constraint(engine: Engine) -> None:
    store = LlmExecutionStore(engine)
    with pytest.raises(IntegrityError):
        _record(store, provider="   ")


def test_0010_downgrade_to_0009_and_reupgrade(engine: Engine) -> None:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    config = _alembic_config(url)
    try:
        command.downgrade(config, REVISION_0009)
        with engine.connect() as connection:
            exists = connection.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema='platform' AND table_name='llm_executions'"
                )
            ).scalar()
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
        assert exists == 0
        assert revision == REVISION_0009
    finally:
        command.upgrade(config, "head")
    with engine.connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    assert revision == REVISION_HEAD
