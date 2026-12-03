"""Domain-neutral reporting value objects.

Governed by:
- PF-10 / SDD 004 §4: shared reporting vocabulary without module-owned rules.
- INV-002 / INV-003: Core defines reusable mechanisms, not Sourcing behavior.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID


class ReportCadence(StrEnum):
    """Calendar cadence associated with a report period."""

    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    ON_DEMAND = "on_demand"


class PublicationStatus(StrEnum):
    """Shared publication lifecycle labels."""

    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    PUBLISHED = "PUBLISHED"


@dataclass(frozen=True)
class ReportingPeriod:
    """Inclusive date range and cadence for a report."""

    period_start: date
    period_end: date
    cadence: ReportCadence

    def __post_init__(self) -> None:
        if (
            not isinstance(self.period_start, date)
            or isinstance(self.period_start, datetime)
            or not isinstance(self.period_end, date)
            or isinstance(self.period_end, datetime)
        ):
            raise ValueError("Reporting period boundaries must be dates.")
        if self.period_end < self.period_start:
            raise ValueError("Reporting period end must not precede its start.")
        if not isinstance(self.cadence, ReportCadence):
            raise ValueError("Reporting cadence must be a ReportCadence value.")


@dataclass(frozen=True)
class DataSnapshotRef:
    """Lineage reference to the immutable data snapshot used by a report."""

    snapshot_id: UUID
    data_cutoff_at: datetime
    kpi_catalog_version: str
    sla_catalog_version: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.snapshot_id, UUID):
            raise ValueError("Snapshot id must be a UUID.")
        if self.data_cutoff_at.tzinfo is None or self.data_cutoff_at.utcoffset() is None:
            raise ValueError("Snapshot cutoff must be timezone-aware.")
        if not self.kpi_catalog_version.strip():
            raise ValueError("KPI catalog version must not be blank.")
        if self.sla_catalog_version is not None and not self.sla_catalog_version.strip():
            raise ValueError("SLA catalog version must not be blank when provided.")


@dataclass(frozen=True)
class KpiDescriptor:
    """Descriptive KPI metadata; the contract does not evaluate formulas."""

    kpi_code: str
    name: str
    owner: str
    unit: str
    formula_summary: str
    catalog_version: str

    def __post_init__(self) -> None:
        if any(
            not value.strip()
            for value in (
                self.kpi_code,
                self.name,
                self.owner,
                self.unit,
                self.formula_summary,
                self.catalog_version,
            )
        ):
            raise ValueError("KPI descriptor fields must not be blank.")


@dataclass(frozen=True)
class ArtifactReference:
    """Metadata reference to a generated report artifact."""

    artifact_id: str
    content_type: str
    format: str
    byte_size: int

    def __post_init__(self) -> None:
        if any(not value.strip() for value in (self.artifact_id, self.content_type, self.format)):
            raise ValueError("Artifact reference text fields must not be blank.")
        if self.byte_size < 0:
            raise ValueError("Artifact byte size must be non-negative.")
