"""PostgreSQL tests for migration 0012 (SDD 004 AC-01)."""

from __future__ import annotations

import logging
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
REVISION_0011 = "0011_sourcing_communications"
REVISION_HEAD = "0012_sourcing_report_narratives"

pytestmark = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)


def _config(url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    return config


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    disabled = {
        name: logger.disabled
        for name, logger in logging.root.manager.loggerDict.items()
        if isinstance(logger, logging.Logger)
    }
    command.upgrade(_config(url), "head")
    db_engine = create_engine(url)
    try:
        yield db_engine
    finally:
        for name, was in disabled.items():
            logging.getLogger(name).disabled = was
        db_engine.dispose()


def test_0012_table_and_m3_contracts_intact(engine: Engine) -> None:
    with engine.connect() as connection:
        exists = connection.execute(
            text(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema='analytics_sourcing' AND table_name='report_narratives'"
            )
        ).scalar_one()
        view_cols = connection.execute(
            text(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_schema='analytics_sourcing' AND table_name='v_report_runs'"
            )
        ).scalar_one()
        constraint = connection.execute(
            text("SELECT count(*) FROM pg_constraint WHERE conname='ck_report_runs_narrative_null'")
        ).scalar_one()
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert exists == 1
    assert view_cols == 16
    assert constraint == 1
    assert revision == REVISION_HEAD


def test_0012_downgrade_to_0011_and_reupgrade(engine: Engine) -> None:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    config = _config(url)
    try:
        command.downgrade(config, REVISION_0011)
        with engine.connect() as connection:
            exists = connection.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema='analytics_sourcing' AND table_name='report_narratives'"
                )
            ).scalar_one()
            runs_exists = connection.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema='analytics_sourcing' AND table_name='report_runs'"
                )
            ).scalar_one()
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
        assert exists == 0
        assert runs_exists == 1
        assert revision == REVISION_0011
    finally:
        command.upgrade(config, "head")
    with engine.connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert revision == REVISION_HEAD
