"""PostgreSQL tests for report submission idempotency and revisions."""

import os
import uuid
from datetime import date
from typing import Any, NoReturn

import pytest
from sqlalchemy import Engine, text
from support import analytics_cases

from app.core.reporting import ReportCadence, ReportingPeriod
from app.modules.sourcing.reporting import (
    ReportSubmissionResult,
    ReportSubmissionService,
    ReportType,
)
from app.modules.sourcing.reporting.service import ReportSubmissionError
from app.modules.sourcing.reporting.store import ReportRunStore, ReportSnapshotIncomplete

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database


@pytest.fixture(autouse=True)
def clean_report_and_analytics_state(sourcing_engine: Engine) -> None:
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM platform.idempotency_keys WHERE job_id IN "
                "(SELECT id FROM platform.jobs WHERE job_type = 'sourcing.report_generation')"
            )
        )
        connection.execute(
            text("DELETE FROM platform.jobs WHERE job_type = 'sourcing.report_generation'")
        )
        connection.execute(
            text(
                "TRUNCATE TABLE analytics_sourcing.report_narratives, "
                "analytics_sourcing.report_runs, "
                + ", ".join(
                    f"analytics_sourcing.{table}" for table in analytics_cases.ANALYTICS_TABLES
                )
            )
        )


def _refresh(engine: Engine) -> None:
    analytics_cases.handler(engine)(analytics_cases.claim(uuid.uuid4()))


def _period(
    start: date = date(2026, 1, 1),
    end: date = date(2026, 1, 31),
    cadence: ReportCadence = ReportCadence.MONTHLY,
) -> ReportingPeriod:
    return ReportingPeriod(start, end, cadence)


def _submit(
    engine: Engine,
    *,
    key: str,
    report_type: ReportType = ReportType.MONTHLY_EXECUTIVE_SUMMARY,
    period: ReportingPeriod | None = None,
    supplier_id: uuid.UUID | None = None,
) -> ReportSubmissionResult:
    service = ReportSubmissionService(engine)
    return service.submit_report(
        report_type=report_type,
        period=_period() if period is None else period,
        submitted_by="owner@example.test",
        idempotency_key=key,
        correlation_id="correlation-1",
        supplier_id=supplier_id,
    )


def _scalar(engine: Engine, sql: str, params: dict[str, object] | None = None) -> object:
    with engine.connect() as connection:
        return connection.execute(text(sql), params or {}).scalar_one()


def test_same_caller_key_returns_existing_run_without_new_job(sourcing_engine: Engine) -> None:
    _refresh(sourcing_engine)

    first = _submit(sourcing_engine, key="same-key")
    replay = _submit(sourcing_engine, key="same-key")

    assert first.created is True
    assert replay.created is False
    assert replay.report_run.id == first.report_run.id
    assert replay.report_run.job_id == first.report_run.job_id
    assert (
        _scalar(
            sourcing_engine,
            "SELECT count(*) FROM platform.jobs WHERE job_type = 'sourcing.report_generation'",
        )
        == 1
    )


def test_new_key_for_same_period_increments_revision(sourcing_engine: Engine) -> None:
    _refresh(sourcing_engine)

    first = _submit(sourcing_engine, key="revision-1")
    second = _submit(sourcing_engine, key="revision-2")

    assert first.report_run.revision_number == 1
    assert second.report_run.revision_number == 2
    assert second.report_run.id != first.report_run.id
    assert second.report_run.snapshot_id == first.report_run.snapshot_id


def test_idempotency_is_caller_scoped(sourcing_engine: Engine) -> None:
    _refresh(sourcing_engine)
    service = ReportSubmissionService(sourcing_engine)
    period = _period()

    owner = service.submit_report(
        report_type=ReportType.MONTHLY_EXECUTIVE_SUMMARY,
        period=period,
        submitted_by="owner@example.test",
        idempotency_key="shared",
    )
    analyst = service.submit_report(
        report_type=ReportType.MONTHLY_EXECUTIVE_SUMMARY,
        period=period,
        submitted_by="analyst@example.test",
        idempotency_key="shared",
    )

    assert owner.created and analyst.created
    assert owner.report_run.id != analyst.report_run.id
    assert owner.report_run.revision_number == 1
    assert analyst.report_run.revision_number == 2


def test_job_creation_rolls_back_if_report_run_insert_fails(
    sourcing_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    _refresh(sourcing_engine)

    def fail_insert(*args: Any, **kwargs: Any) -> NoReturn:
        raise RuntimeError("forced report insert failure")

    monkeypatch.setattr(ReportRunStore, "create_in_session", fail_insert)

    with pytest.raises(RuntimeError, match="forced report insert failure"):
        ReportSubmissionService(sourcing_engine).submit_report(
            report_type=ReportType.MONTHLY_EXECUTIVE_SUMMARY,
            period=_period(),
            submitted_by="owner@example.test",
            idempotency_key="atomic-failure",
        )

    assert (
        _scalar(
            sourcing_engine,
            "SELECT count(*) FROM platform.jobs WHERE job_type = 'sourcing.report_generation'",
        )
        == 0
    )
    assert (
        _scalar(
            sourcing_engine,
            "SELECT count(*) FROM analytics_sourcing.report_runs",
        )
        == 0
    )


def test_on_demand_supplier_scope_is_persisted(sourcing_engine: Engine) -> None:
    _refresh(sourcing_engine)

    supplier_id = uuid.UUID(analytics_cases.SUPPLIER_ID)
    submitted = _submit(
        sourcing_engine,
        key="supplier-scope",
        report_type=ReportType.ON_DEMAND,
        period=_period(cadence=ReportCadence.ON_DEMAND),
        supplier_id=supplier_id,
    )

    assert submitted.report_run.supplier_id == supplier_id


@pytest.mark.parametrize(
    ("report_type", "period", "supplier_id"),
    [
        (
            ReportType.ON_DEMAND,
            _period(cadence=ReportCadence.ON_DEMAND),
            "not-a-uuid",
        ),
        (
            ReportType.DAILY_OPERATIONAL_DIGEST,
            _period(cadence=ReportCadence.MONTHLY),
            None,
        ),
        (
            ReportType.MONTHLY_EXECUTIVE_SUMMARY,
            _period(date(2026, 1, 2), date(2026, 1, 31)),
            None,
        ),
        (
            ReportType.MONTHLY_EXECUTIVE_SUMMARY,
            _period(date(2026, 1, 1), date(2026, 2, 28)),
            None,
        ),
    ],
)
def test_invalid_scope_or_period_is_rejected_before_job_creation(
    sourcing_engine: Engine,
    report_type: ReportType,
    period: ReportingPeriod,
    supplier_id: str | None,
) -> None:
    _refresh(sourcing_engine)

    with pytest.raises(ReportSubmissionError):
        ReportSubmissionService(sourcing_engine).submit_report(
            report_type=report_type,
            period=period,
            submitted_by="owner@example.test",
            idempotency_key="invalid",
            supplier_id=supplier_id,
        )

    assert (
        _scalar(
            sourcing_engine,
            "SELECT count(*) FROM platform.jobs WHERE job_type = 'sourcing.report_generation'",
        )
        == 0
    )


def test_incomplete_legacy_refresh_is_not_submittable(sourcing_engine: Engine) -> None:
    _refresh(sourcing_engine)
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE analytics_sourcing.refresh_runs "
                "SET reporting_inputs_complete = false WHERE status = 'SUCCEEDED'"
            )
        )

    with pytest.raises(ReportSnapshotIncomplete, match="complete analytics refresh"):
        _submit(sourcing_engine, key="incomplete")

    assert (
        _scalar(
            sourcing_engine,
            "SELECT count(*) FROM platform.jobs WHERE job_type = 'sourcing.report_generation'",
        )
        == 0
    )
