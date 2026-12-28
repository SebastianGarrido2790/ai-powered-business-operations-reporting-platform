"""PostgreSQL tests for asynchronous Sourcing report generation."""

import os
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from support import analytics_cases

from app.core.persistence.job_store import JobClaim
from app.core.reporting import ReportCadence, ReportingPeriod
from app.modules.sourcing.reporting import (
    ReportGenerationHandler,
    ReportRunStore,
    ReportSnapshotBuilder,
    ReportSubmissionResult,
    ReportSubmissionService,
    ReportType,
)
from app.workers.dispatcher import PermanentJobError, TransientJobError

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


def _refresh(engine: Engine) -> uuid.UUID:
    result = analytics_cases.handler(engine)(analytics_cases.claim(uuid.uuid4()))
    return uuid.UUID(str(result["refresh_run_id"]))


def _period(start: date, end: date, cadence: ReportCadence) -> ReportingPeriod:
    return ReportingPeriod(start, end, cadence)


def _submit(
    engine: Engine,
    *,
    report_type: ReportType,
    period: ReportingPeriod,
    key: str,
    supplier_id: uuid.UUID | None = None,
) -> ReportSubmissionResult:
    return ReportSubmissionService(engine).submit_report(
        report_type=report_type,
        period=period,
        submitted_by="reporter@example.test",
        idempotency_key=key,
        supplier_id=supplier_id,
    )


def _handler(engine: Engine, *, budget_seconds: int = 120) -> ReportGenerationHandler:
    return ReportGenerationHandler(
        engine=engine,
        store=ReportRunStore(engine),
        builder=ReportSnapshotBuilder(sla_catalog=analytics_cases.catalog()),
        budget_seconds=budget_seconds,
    )


def _claim(job_id: uuid.UUID, payload: dict[str, Any], *, attempt: int = 1) -> JobClaim:
    return JobClaim(
        job_id=job_id,
        job_type="sourcing.report_generation",
        payload=payload,
        attempt_number=attempt,
        max_attempts=3,
        correlation_id=None,
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )


def _claim_for(submission: Any, *, attempt: int = 1) -> JobClaim:
    report = submission.report_run
    return _claim(
        report.job_id,
        {
            "report_run_id": str(report.id),
            "report_type": report.report_type.value,
            "period_start": report.period.period_start.isoformat(),
            "period_end": report.period.period_end.isoformat(),
            "supplier_id": None if report.supplier_id is None else str(report.supplier_id),
        },
        attempt=attempt,
    )


def _query(
    engine: Engine, sql: str, params: dict[str, object] | None = None
) -> list[tuple[object, ...]]:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(sql), params or {}).all()]


@pytest.mark.parametrize(
    ("report_type", "period"),
    [
        (
            ReportType.DAILY_OPERATIONAL_DIGEST,
            _period(date(2026, 1, 14), date(2026, 1, 14), ReportCadence.DAILY),
        ),
        (
            ReportType.WEEKLY_SUPPLIER_PERFORMANCE,
            _period(date(2026, 1, 1), date(2026, 1, 7), ReportCadence.WEEKLY),
        ),
        (
            ReportType.MONTHLY_EXECUTIVE_SUMMARY,
            _period(date(2026, 1, 1), date(2026, 1, 31), ReportCadence.MONTHLY),
        ),
        (
            ReportType.ON_DEMAND,
            _period(date(2026, 1, 1), date(2026, 1, 15), ReportCadence.ON_DEMAND),
        ),
    ],
)
def test_all_report_types_complete_with_traceable_immutable_snapshots(
    sourcing_engine: Engine,
    report_type: ReportType,
    period: ReportingPeriod,
) -> None:
    refresh_id = _refresh(sourcing_engine)
    submitted = _submit(
        sourcing_engine,
        report_type=report_type,
        period=period,
        key=f"run-{report_type.value}",
    )

    summary = _handler(sourcing_engine)(_claim_for(submitted))

    assert summary["generation_status"] == "COMPLETED"
    expected_publication = (
        "DRAFT" if report_type is ReportType.MONTHLY_EXECUTIVE_SUMMARY else "PUBLISHED"
    )
    assert summary["publication_status"] == expected_publication
    assert summary["analytics_refresh_run_id"] == str(refresh_id)

    stored = _query(
        sourcing_engine,
        "SELECT kpi_snapshot, risk_summary, evidence_refs, narrative, "
        "analytics_refresh_run_id, generation_status FROM analytics_sourcing.report_runs "
        "WHERE id = :id",
        {"id": submitted.report_run.id},
    )[0]
    assert stored[0] is not None and stored[1] is not None and stored[2] is not None
    assert stored[3] is None
    assert stored[4] == refresh_id
    assert stored[5] == "COMPLETED"

    replay = _handler(sourcing_engine)(_claim_for(submitted))
    assert replay == summary
    assert _query(
        sourcing_engine,
        "SELECT count(*) FROM analytics_sourcing.report_runs WHERE id = :id",
        {"id": submitted.report_run.id},
    ) == [(1,)]


def test_supplier_scoped_on_demand_filters_supplier_rows_but_labels_global_risk(
    sourcing_engine: Engine,
) -> None:
    _refresh(sourcing_engine)
    submitted = _submit(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        period=_period(date(2026, 1, 1), date(2026, 1, 15), ReportCadence.ON_DEMAND),
        key="scoped",
        supplier_id=uuid.UUID(analytics_cases.SUPPLIER_ID),
    )

    _handler(sourcing_engine)(_claim_for(submitted))
    report = ReportRunStore(sourcing_engine).get(submitted.report_run.id)
    assert report is not None
    assert report.kpi_snapshot is not None
    assert report.kpi_snapshot["scope"]["type"] == "supplier"
    supplier_id = str(submitted.report_run.supplier_id)
    assert all(row["supplier_id"] == supplier_id for row in report.kpi_snapshot["kpis"])
    assert all(
        str(row["supplier_id"]) == supplier_id
        for row in report.kpi_snapshot["supplier_performance"]
    )
    assert report.risk_summary is not None
    assert report.risk_summary["scope"] == "global"


def test_generation_rebinds_lineage_to_the_current_complete_refresh(
    sourcing_engine: Engine,
) -> None:
    first_refresh = _refresh(sourcing_engine)
    submitted = _submit(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        period=_period(date(2026, 1, 1), date(2026, 1, 15), ReportCadence.ON_DEMAND),
        key="refresh-race",
    )
    second_refresh = _refresh(sourcing_engine)
    assert second_refresh != first_refresh

    summary = _handler(sourcing_engine)(_claim_for(submitted))

    assert summary["analytics_refresh_run_id"] == str(second_refresh)
    assert summary["analytics_refresh_run_id"] != str(first_refresh)


def test_missing_supplier_fails_with_safe_code(sourcing_engine: Engine) -> None:
    _refresh(sourcing_engine)
    missing_supplier = uuid.UUID("99999999-9999-9999-9999-999999999999")
    submitted = _submit(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        period=_period(date(2026, 1, 1), date(2026, 1, 15), ReportCadence.ON_DEMAND),
        key="missing-supplier",
        supplier_id=missing_supplier,
    )

    with pytest.raises(PermanentJobError, match="REPORT_ANALYTICS_DATA_UNAVAILABLE"):
        _handler(sourcing_engine)(_claim_for(submitted))

    report = ReportRunStore(sourcing_engine).get(submitted.report_run.id)
    assert report is not None
    assert report.generation_status.value == "FAILED"
    assert report.error_code == "REPORT_ANALYTICS_DATA_UNAVAILABLE"
    assert "99999999" not in str(report.error_message)


def test_budget_timeout_is_retryable_and_retry_completes(sourcing_engine: Engine) -> None:
    _refresh(sourcing_engine)
    submitted = _submit(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        period=_period(date(2026, 1, 1), date(2026, 1, 15), ReportCadence.ON_DEMAND),
        key="budget-retry",
    )

    with pytest.raises(TransientJobError, match="REPORT_GENERATION_BUDGET_EXCEEDED"):
        _handler(sourcing_engine, budget_seconds=0)(_claim_for(submitted))

    running = ReportRunStore(sourcing_engine).get(submitted.report_run.id)
    assert running is not None
    assert running.generation_status.value == "RUNNING"

    completed = _handler(sourcing_engine)(_claim_for(submitted, attempt=2))
    assert completed["generation_status"] == "COMPLETED"


def test_job_payload_mismatch_fails_without_exposing_details(sourcing_engine: Engine) -> None:
    _refresh(sourcing_engine)
    submitted = _submit(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        period=_period(date(2026, 1, 1), date(2026, 1, 15), ReportCadence.ON_DEMAND),
        key="payload",
    )
    claim = _claim_for(submitted)
    altered = dict(claim.payload)
    altered["period_end"] = "2099-12-31"

    with pytest.raises(PermanentJobError, match="REPORT_PAYLOAD_INVALID"):
        _handler(sourcing_engine)(
            JobClaim(
                job_id=claim.job_id,
                job_type=claim.job_type,
                payload=altered,
                attempt_number=claim.attempt_number,
                max_attempts=claim.max_attempts,
                correlation_id=claim.correlation_id,
                lease_until=claim.lease_until,
            )
        )
