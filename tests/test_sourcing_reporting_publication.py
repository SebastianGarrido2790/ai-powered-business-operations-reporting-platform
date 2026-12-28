"""PostgreSQL tests for executive report publication and deterministic exports."""

import os
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError
from support import analytics_cases

from app.core.persistence.job_store import JobClaim
from app.core.reporting import ReportingPeriod
from app.modules.sourcing.reporting import (
    PublicationService,
    ReportGenerationHandler,
    ReportProjectionService,
    ReportRunStore,
    ReportSnapshotBuilder,
    ReportSubmissionService,
    ReportType,
)
from app.modules.sourcing.reporting.projections import ReportProjectionError
from app.modules.sourcing.reporting.store import ReportTransitionRejected
from app.modules.sourcing.reporting.types import ReportRun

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


def _report(
    engine: Engine,
    *,
    report_type: ReportType = ReportType.MONTHLY_EXECUTIVE_SUMMARY,
) -> ReportRun | None:
    analytics_cases.handler(engine)(analytics_cases.claim(uuid.uuid4()))
    cadence = report_type.cadence
    start, end = (
        (date(2026, 1, 1), date(2026, 1, 31))
        if report_type is ReportType.MONTHLY_EXECUTIVE_SUMMARY
        else (date(2026, 1, 14), date(2026, 1, 14))
    )
    submission = ReportSubmissionService(engine).submit_report(
        report_type=report_type,
        period=ReportingPeriod(start, end, cadence),
        submitted_by="reviewer@example.test",
        idempotency_key=f"report-{uuid.uuid4()}",
    )
    claim = JobClaim(
        job_id=submission.report_run.job_id,
        job_type="sourcing.report_generation",
        payload={
            "report_run_id": str(submission.report_run.id),
            "report_type": report_type.value,
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
            "supplier_id": None,
        },
        attempt_number=1,
        max_attempts=3,
        correlation_id=None,
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )
    handler = ReportGenerationHandler(
        engine=engine,
        store=ReportRunStore(engine),
        builder=ReportSnapshotBuilder(sla_catalog=analytics_cases.catalog()),
    )
    handler(claim)
    return ReportRunStore(engine).get(submission.report_run.id)


def test_executive_validation_records_actor_and_rejects_second_transition(
    sourcing_engine: Engine,
) -> None:
    report = _report(sourcing_engine)
    assert report is not None
    assert report.publication_status.value == "DRAFT"

    validated = PublicationService(sourcing_engine).validate_executive_report(
        report.id,
        validated_by="executive-reviewer",
        target_status="VALIDATED",
        notes="Reviewed against the source period.",
        correlation_id="validation-test-1",
    )

    assert validated.publication_status.value == "VALIDATED"
    assert validated.validated_by == "executive-reviewer"
    assert validated.validated_at is not None
    assert validated.validation_correlation_id == "validation-test-1"
    assert validated.validation_notes == "Reviewed against the source period."

    with pytest.raises(DBAPIError):
        with sourcing_engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE analytics_sourcing.report_runs "
                    "SET validation_correlation_id = 'tampered' WHERE id = :id"
                ),
                {"id": report.id},
            )

    with pytest.raises(ReportTransitionRejected):
        PublicationService(sourcing_engine).validate_executive_report(
            report.id,
            validated_by="another-reviewer",
            target_status="PUBLISHED",
        )


def test_publication_rejects_nonexecutive_and_blank_identity(sourcing_engine: Engine) -> None:
    operational = _report(
        sourcing_engine,
        report_type=ReportType.DAILY_OPERATIONAL_DIGEST,
    )
    assert operational is not None

    with pytest.raises(ReportTransitionRejected):
        PublicationService(sourcing_engine).validate_executive_report(
            operational.id,
            validated_by="reviewer",
            target_status="PUBLISHED",
        )
    with pytest.raises(ReportTransitionRejected):
        PublicationService(sourcing_engine).validate_executive_report(
            uuid.uuid4(),
            validated_by=" ",
            target_status="VALIDATED",
        )


def test_completed_snapshot_cannot_be_changed_but_publication_can_change(
    sourcing_engine: Engine,
) -> None:
    report = _report(sourcing_engine)
    assert report is not None

    with pytest.raises(DBAPIError):
        with sourcing_engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE analytics_sourcing.report_runs SET kpi_snapshot = '{}'::jsonb "
                    "WHERE id = :id"
                ),
                {"id": report.id},
            )
    PublicationService(sourcing_engine).validate_executive_report(
        report.id,
        validated_by="reviewer",
        target_status="PUBLISHED",
    )
    stored = ReportRunStore(sourcing_engine).get(report.id)
    assert stored is not None
    assert stored.publication_status.value == "PUBLISHED"


def test_json_and_csv_projections_are_deterministic(sourcing_engine: Engine) -> None:
    report = _report(sourcing_engine)
    assert report is not None
    projection = ReportProjectionService()

    json_first = projection.to_json(report)
    csv_first = projection.to_csv(report)

    assert json_first == projection.to_json(report)
    assert csv_first == projection.to_csv(report)
    assert b'"narrative"' not in json_first
    assert csv_first.startswith(
        b"kpi_code,supplier_name,currency,period_start,period_end,value,"
        b"numerator,denominator,eligible_count,warning_count\n"
    )


def test_incomplete_or_failed_report_cannot_be_exported(sourcing_engine: Engine) -> None:
    report = _report(sourcing_engine)
    assert report is not None
    projection = ReportProjectionService()

    from dataclasses import replace

    from app.modules.sourcing.reporting.types import ReportGenerationStatus

    failed = replace(report, generation_status=ReportGenerationStatus.FAILED)
    with pytest.raises(ReportProjectionError):
        projection.to_json(failed)
    with pytest.raises(ReportProjectionError):
        projection.to_csv(failed)
