"""Module wiring tests for the SDD 003 analytics refresh handler."""

from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import ValidationError
from sqlalchemy import Engine

from app.core.persistence.job_store import JobClaim
from app.modules.sourcing import SourcingModuleContract, create_sourcing_module
from app.modules.sourcing.analytics import AnalyticsRefreshHandler
from app.modules.sourcing.config.settings import SourcingSettings
from app.workers.dispatcher import JobDispatcher, WorkerRuntime

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOURCES_FILE = PROJECT_ROOT / "config" / "sourcing" / "sources.yaml"
VALIDATION_FILE = PROJECT_ROOT / "config" / "sourcing" / "validation.yaml"
SLA_FILE = PROJECT_ROOT / "config" / "sourcing" / "slas.yaml"


class _Runtime:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        return self._engine


@pytest.fixture
def configured_module(monkeypatch: pytest.MonkeyPatch) -> SourcingModuleContract:
    monkeypatch.setenv("SOURCING_SOURCES_FILE", str(SOURCES_FILE))
    monkeypatch.setenv("SOURCING_VALIDATION_FILE", str(VALIDATION_FILE))
    monkeypatch.setenv("SOURCING_SLA_FILE", str(SLA_FILE))
    return create_sourcing_module()


def test_module_registers_the_analytics_refresh_job_type(
    configured_module: SourcingModuleContract, sourcing_engine: Engine
) -> None:
    """Registration uses the dispatcher owner namespace and the loaded catalog."""
    dispatcher = JobDispatcher(runtime=cast(WorkerRuntime, _Runtime(sourcing_engine)))

    configured_module.register_job_handlers(dispatcher)

    assert dispatcher.has_handler("sourcing.ingestion")
    assert dispatcher.has_handler("sourcing.analytics_refresh")


def test_registered_handler_is_the_analytics_refresh_handler(
    configured_module: SourcingModuleContract, sourcing_engine: Engine
) -> None:
    """The registered callable is the SDD 003 handler, not a placeholder."""
    registered: list[tuple[str, Callable[[JobClaim], Any], str | None]] = []

    class _RecordingDispatcher:
        runtime = _Runtime(sourcing_engine)

        def register(
            self,
            job_type: str,
            handler: Callable[[JobClaim], Any],
            *,
            owner: str | None = None,
        ) -> None:
            registered.append((job_type, handler, owner))

    configured_module.register_job_handlers(_RecordingDispatcher())

    analytics = [entry for entry in registered if entry[0] == "sourcing.analytics_refresh"]
    assert len(analytics) == 1
    _, handler, owner = analytics[0]
    assert owner == "sourcing"
    assert isinstance(handler, AnalyticsRefreshHandler)


def test_analytics_budget_setting_defaults_and_bounds() -> None:
    """The refresh budget shares the worker lease bounds of the ingestion budget."""
    assert SourcingSettings().analytics_refresh_budget_seconds == 240
    assert (
        SourcingSettings(analytics_refresh_budget_seconds=30).analytics_refresh_budget_seconds == 30
    )
    assert (
        SourcingSettings(analytics_refresh_budget_seconds=290).analytics_refresh_budget_seconds
        == 290
    )

    with pytest.raises(ValidationError):
        SourcingSettings(analytics_refresh_budget_seconds=29)
    with pytest.raises(ValidationError):
        SourcingSettings(analytics_refresh_budget_seconds=291)


def test_analytics_budget_setting_is_read_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Operators can tune the refresh budget without code changes."""
    monkeypatch.setenv("SOURCING_ANALYTICS_REFRESH_BUDGET_SECONDS", "120")

    assert SourcingSettings().analytics_refresh_budget_seconds == 120
