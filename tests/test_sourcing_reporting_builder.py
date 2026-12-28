"""PostgreSQL tests for aggregate and custom-period report snapshot assembly."""

import os
import uuid
from datetime import date

import pytest
from sqlalchemy import Engine, text
from support import analytics_cases

from app.core.reporting import ReportCadence, ReportingPeriod
from app.modules.sourcing.reporting import (
    ReportRun,
    ReportRunStore,
    ReportSnapshotBuilder,
    ReportSubmissionService,
    ReportType,
)
from app.modules.sourcing.reporting.builder import GeneratedReportSnapshot
from app.modules.sourcing.reporting.store import ReportSnapshotIncomplete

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


def _prepare(
    engine: Engine,
    *,
    report_type: ReportType,
    start: date,
    end: date,
    cadence: ReportCadence,
    supplier_id: uuid.UUID | None = None,
) -> ReportRun:
    analytics_cases.handler(engine)(analytics_cases.claim(uuid.uuid4()))
    return (
        ReportSubmissionService(engine)
        .submit_report(
            report_type=report_type,
            period=ReportingPeriod(start, end, cadence),
            submitted_by="builder@example.test",
            idempotency_key=f"builder-{uuid.uuid4()}",
            supplier_id=supplier_id,
        )
        .report_run
    )


def _build(engine: Engine, report_id: uuid.UUID) -> GeneratedReportSnapshot:
    report = ReportRunStore(engine).get(report_id)
    assert report is not None
    builder = ReportSnapshotBuilder(sla_catalog=analytics_cases.catalog())
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as connection:
        with connection.begin():
            return builder.build(connection, report, budget_check=lambda: None)


def test_month_aligned_builder_reads_immutable_aggregate_outputs(
    sourcing_engine: Engine,
) -> None:
    report = _prepare(
        sourcing_engine,
        report_type=ReportType.MONTHLY_EXECUTIVE_SUMMARY,
        start=date(2026, 1, 1),
        end=date(2026, 1, 31),
        cadence=ReportCadence.MONTHLY,
    )

    snapshot = _build(sourcing_engine, report.id)

    assert snapshot.data_snapshot.snapshot_id == report.snapshot_id
    assert snapshot.kpi_snapshot["kpis"]
    assert snapshot.kpi_snapshot["supplier_performance"]
    assert snapshot.kpi_snapshot["sla_compliance"]
    assert snapshot.risk_summary["scope"] == "global"
    assert snapshot.evidence_refs["scope"] == "global"


def test_custom_period_uses_fact_derived_values_and_quarantine_snapshot(
    sourcing_engine: Engine,
) -> None:
    report = _prepare(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        start=date(2026, 1, 1),
        end=date(2026, 1, 15),
        cadence=ReportCadence.ON_DEMAND,
        supplier_id=uuid.UUID(analytics_cases.SUPPLIER_ID),
    )

    snapshot = _build(sourcing_engine, report.id)

    assert snapshot.kpi_snapshot["scope"]["type"] == "supplier"
    assert all(
        row["supplier_id"] == analytics_cases.SUPPLIER_ID for row in snapshot.kpi_snapshot["kpis"]
    )
    assert snapshot.kpi_snapshot["supplier_performance"][0]["otd_rate"] == "1.0000"
    assert snapshot.risk_summary["quarantined_source_record_count"] == 1
    assert snapshot.risk_summary["scope"] == "global"


def test_custom_period_includes_out_of_period_requisition_link_context(
    sourcing_engine: Engine,
) -> None:
    report = _prepare(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        start=date(2026, 1, 1),
        end=date(2026, 1, 15),
        cadence=ReportCadence.ON_DEMAND,
    )
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE analytics_sourcing.fact_requisitions SET requested_on = DATE '2025-12-31' "
                "WHERE refresh_run_id = :run AND id = :id"
            ),
            {"run": report.snapshot_id, "id": analytics_cases.REQUISITION_ID},
        )

    snapshot = _build(sourcing_engine, report.id)
    quote_response = next(
        row for row in snapshot.kpi_snapshot["kpis"] if row["kpi_code"] == "AVG_QUOTE_RESPONSE_DAYS"
    )
    assert quote_response["value"] == "5.00"
    assert quote_response["unlinked_count"] == 0


def test_custom_period_includes_out_of_period_matching_quote_context(
    sourcing_engine: Engine,
) -> None:
    report = _prepare(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        start=date(2026, 1, 1),
        end=date(2026, 1, 15),
        cadence=ReportCadence.ON_DEMAND,
    )
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE analytics_sourcing.fact_quotes SET quoted_on = DATE '2025-12-31' "
                "WHERE refresh_run_id = :run AND id = :id"
            ),
            {"run": report.snapshot_id, "id": analytics_cases.QUOTE_ID},
        )

    snapshot = _build(sourcing_engine, report.id)
    variance = next(
        row
        for row in snapshot.kpi_snapshot["kpis"]
        if row["kpi_code"] == "QUOTE_TO_PO_PRICE_VARIANCE"
    )
    assert variance["value"] == "0.200000"
    assert variance["eligible_count"] == 1


def test_supplier_reconciliation_status_is_in_custom_quality_counts(
    sourcing_engine: Engine,
) -> None:
    report = _prepare(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        start=date(2026, 1, 1),
        end=date(2026, 1, 15),
        cadence=ReportCadence.ON_DEMAND,
    )
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE analytics_sourcing.dim_suppliers SET reconciliation_status = 'AMBIGUOUS' "
                "WHERE refresh_run_id = :run AND id = :id"
            ),
            {"run": report.snapshot_id, "id": analytics_cases.SUPPLIER_ID},
        )

    snapshot = _build(sourcing_engine, report.id)

    assert snapshot.kpi_snapshot["data_quality"]["ambiguous_by_entity"]["supplier"] == 1
    assert snapshot.risk_summary["ambiguous_link_count"] == 1


def test_aggregate_builder_rejects_catalog_lineage_mismatch(
    sourcing_engine: Engine,
) -> None:
    report = _prepare(
        sourcing_engine,
        report_type=ReportType.MONTHLY_EXECUTIVE_SUMMARY,
        start=date(2026, 1, 1),
        end=date(2026, 1, 31),
        cadence=ReportCadence.MONTHLY,
    )
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE analytics_sourcing.agg_operational_kpis "
                "SET kpi_catalog_version = '0.9.0' "
                "WHERE refresh_run_id = :run"
            ),
            {"run": report.snapshot_id},
        )

    with pytest.raises(ReportSnapshotIncomplete, match="lineage"):
        _build(sourcing_engine, report.id)


def test_aggregate_snapshot_row_order_is_deterministic(sourcing_engine: Engine) -> None:
    report = _prepare(
        sourcing_engine,
        report_type=ReportType.MONTHLY_EXECUTIVE_SUMMARY,
        start=date(2026, 1, 1),
        end=date(2026, 1, 31),
        cadence=ReportCadence.MONTHLY,
    )

    first = _build(sourcing_engine, report.id)
    second = _build(sourcing_engine, report.id)

    assert first == second


def test_builder_fails_closed_for_legacy_or_missing_status_snapshots(
    sourcing_engine: Engine,
) -> None:
    report = _prepare(
        sourcing_engine,
        report_type=ReportType.ON_DEMAND,
        start=date(2026, 1, 1),
        end=date(2026, 1, 15),
        cadence=ReportCadence.ON_DEMAND,
    )
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE analytics_sourcing.refresh_runs "
                "SET reporting_inputs_complete = false WHERE refresh_run_id = :id"
            ),
            {"id": report.snapshot_id},
        )

    with pytest.raises(ReportSnapshotIncomplete):
        _build(sourcing_engine, report.id)

    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE analytics_sourcing.refresh_runs "
                "SET reporting_inputs_complete = true WHERE refresh_run_id = :id"
            ),
            {"id": report.snapshot_id},
        )
        connection.execute(
            text(
                "UPDATE analytics_sourcing.fact_quotes SET validation_status = NULL "
                "WHERE refresh_run_id = :id"
            ),
            {"id": report.snapshot_id},
        )

    with pytest.raises(ReportSnapshotIncomplete, match="validation status"):
        _build(sourcing_engine, report.id)
