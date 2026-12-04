"""Pure deterministic JSON and CSV projection tests."""

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.core.reporting import DataSnapshotRef, PublicationStatus, ReportCadence, ReportingPeriod
from app.modules.sourcing.reporting import ReportProjectionService, ReportType
from app.modules.sourcing.reporting.projections import ReportProjectionError
from app.modules.sourcing.reporting.types import ReportGenerationStatus, ReportRun


def _report(
    *,
    generation_status: ReportGenerationStatus = ReportGenerationStatus.COMPLETED,
) -> ReportRun:
    now = datetime(2026, 1, 31, 23, 59, tzinfo=UTC)
    return ReportRun(
        id=uuid.UUID("11111111-1111-1111-1111-111111111111"),
        job_id=uuid.UUID("22222222-2222-2222-2222-222222222222"),
        report_type=ReportType.DAILY_OPERATIONAL_DIGEST,
        period=ReportingPeriod(
            date(2026, 1, 31),
            date(2026, 1, 31),
            ReportCadence.DAILY,
        ),
        supplier_id=None,
        data_snapshot=DataSnapshotRef(
            uuid.UUID("33333333-3333-3333-3333-333333333333"),
            now,
            "1.0.0",
            "1.0.0+abc",
        ),
        revision_number=1,
        idempotency_key="projection-test",
        submitted_by="reporter",
        correlation_id=None,
        kpi_snapshot={
            "kpis": [
                {
                    "kpi_code": "OTD_RATE",
                    "supplier_name": "Acme",
                    "currency": None,
                    "period_start": "2026-01-31",
                    "period_end": "2026-01-31",
                    "value": Decimal("0.7500"),
                    "numerator": Decimal("3"),
                    "denominator": Decimal("4"),
                    "eligible_count": 4,
                    "warning_count": 1,
                }
            ]
        },
        risk_summary={"late_delivery_count": 1},
        evidence_refs={"late_deliveries": ["44444444-4444-4444-4444-444444444444"]},
        narrative=None,
        generation_status=generation_status,
        publication_status=PublicationStatus.PUBLISHED,
        validated_by=None,
        validated_at=None,
        validation_correlation_id=None,
        validation_notes=None,
        error_code=None,
        error_message=None,
        started_at=now,
        completed_at=now if generation_status is ReportGenerationStatus.COMPLETED else None,
        duration_ms=10,
        created_at=now,
        updated_at=now,
    )


def test_json_and_csv_projection_bytes_are_stable() -> None:
    projection = ReportProjectionService()
    report = _report()

    json_bytes = projection.to_json(report)
    csv_bytes = projection.to_csv(report)

    assert json_bytes == projection.to_json(report)
    assert csv_bytes == projection.to_csv(report)
    assert b"0.7500" in json_bytes
    assert b"0.7500" in csv_bytes
    assert b"narrative" not in json_bytes
    assert csv_bytes.endswith(b"4,1\n")


def test_failed_report_snapshot_is_not_exportable() -> None:
    projection = ReportProjectionService()
    failed = _report(generation_status=ReportGenerationStatus.FAILED)

    with pytest.raises(ReportProjectionError):
        projection.to_json(failed)
    with pytest.raises(ReportProjectionError):
        projection.to_csv(failed)


@pytest.mark.parametrize("name", ["=1+1", "  +SUM(A1:A2)", "\t@HYPERLINK"])
def test_csv_neutralizes_formula_like_supplier_names(name: str) -> None:
    report = _report()
    assert report.kpi_snapshot is not None
    snapshot = {
        **report.kpi_snapshot,
        "kpis": [
            {
                **report.kpi_snapshot["kpis"][0],
                "supplier_name": name,
            }
        ],
    }
    protected = replace(report, kpi_snapshot=snapshot)

    content = ReportProjectionService().to_csv(protected)

    assert ("'" + name).encode("utf-8") in content
