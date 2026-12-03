"""Tests for Platform Core reporting value objects (PF-10 / SDD 004)."""

import ast
from dataclasses import FrozenInstanceError
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from app.core.reporting import (
    ArtifactReference,
    DataSnapshotRef,
    KpiDescriptor,
    PublicationStatus,
    ReportCadence,
    ReportingPeriod,
)


def test_reporting_period_is_inclusive_and_immutable() -> None:
    period = ReportingPeriod(
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        cadence=ReportCadence.MONTHLY,
    )

    assert period.period_start == date(2026, 1, 1)
    with pytest.raises(FrozenInstanceError):
        period.period_start = date(2026, 2, 1)  # type: ignore[misc]


@pytest.mark.parametrize(
    ("start", "end", "cadence"),
    [
        (date(2026, 2, 1), date(2026, 1, 31), ReportCadence.MONTHLY),
        (datetime(2026, 1, 1, tzinfo=UTC), date(2026, 1, 31), ReportCadence.MONTHLY),
        (date(2026, 1, 1), date(2026, 1, 31), "monthly"),
    ],
)
def test_reporting_period_rejects_invalid_boundaries_or_cadence(
    start: date, end: date, cadence: ReportCadence
) -> None:
    with pytest.raises(ValueError):
        ReportingPeriod(start, end, cadence)


def test_snapshot_reference_requires_aware_cutoff_and_catalog_lineage() -> None:
    snapshot_id = uuid4()
    cutoff = datetime(2026, 1, 31, 23, 59, tzinfo=UTC)
    ref = DataSnapshotRef(snapshot_id, cutoff, "1.0.0", "1.1.0+abc")
    assert ref.snapshot_id == snapshot_id

    with pytest.raises(ValueError, match="timezone-aware"):
        DataSnapshotRef(snapshot_id, datetime(2026, 1, 31), "1.0.0")
    with pytest.raises(ValueError, match="must not be blank"):
        DataSnapshotRef(snapshot_id, cutoff, " ")


def test_kpi_descriptor_is_descriptive_and_rejects_blank_metadata() -> None:
    descriptor = KpiDescriptor(
        kpi_code="OTD_RATE",
        name="On time delivery",
        owner="Sourcing",
        unit="ratio",
        formula_summary="on-time deliveries divided by eligible deliveries",
        catalog_version="1.0.0",
    )
    assert descriptor.kpi_code == "OTD_RATE"
    with pytest.raises(ValueError, match="must not be blank"):
        KpiDescriptor("", "name", "owner", "unit", "summary", "1.0.0")


def test_artifact_reference_validates_size_and_metadata() -> None:
    assert ArtifactReference("r1", "text/csv", "csv", 10).byte_size == 10
    with pytest.raises(ValueError, match="non-negative"):
        ArtifactReference("r1", "text/csv", "csv", -1)


def test_publication_status_contract_values_are_closed() -> None:
    assert {status.value for status in PublicationStatus} == {
        "DRAFT",
        "VALIDATED",
        "PUBLISHED",
    }


def test_core_reporting_has_no_module_or_database_imports() -> None:
    package_dir = Path(__file__).resolve().parents[1] / "src" / "app" / "core" / "reporting"
    for source in package_dir.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        imports = [node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
        imports.extend(
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, ast.Import)
            for alias in node.names
        )
        assert not any(
            item.startswith(("app.modules.sourcing", "sqlalchemy", "psycopg", "app.core.database"))
            for item in imports
        ), source
