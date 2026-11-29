"""Type definitions for KPI results, SLA evaluations, and risk summaries.

Governed by:
- M3-D03.1: eligibility, warning inclusion, exclusion counts, source-qualified grain.
- M2-D05: dates, decimals, ISO currencies.
- INV-010: immutable types for determinism.
- INV-017: no new engine, service, or infrastructure.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from .catalog import KPI_CATALOG_VERSION


class ReconciliationStatus(StrEnum):
    UNRESOLVED = "UNRESOLVED"
    AMBIGUOUS = "AMBIGUOUS"
    CONFIRMED = "CONFIRMED"


class ValidationStatus(StrEnum):
    VALID = "VALID"
    WARNING = "WARNING"
    QUARANTINED = "QUARANTINED"


@dataclass(frozen=True)
class Period:
    """Inclusive calendar period and snapshot cutoff."""

    start: date
    end: date
    cutoff: datetime


@dataclass(frozen=True)
class QualitySnapshot:
    """Snapshot-quality counts by entity type at cutoff."""

    quarantined_by_entity: Mapping[str, int]
    warning_by_entity: Mapping[str, int]
    unresolved_by_entity: Mapping[str, int]
    ambiguous_by_entity: Mapping[str, int]


@dataclass(frozen=True)
class DataQualitySummary:
    """Grouped data-quality component counts for the period and cutoff."""

    quarantined_by_entity: Mapping[str, int] = field(default_factory=dict)
    warning_by_entity: Mapping[str, int] = field(default_factory=dict)
    unresolved_by_entity: Mapping[str, int] = field(default_factory=dict)
    ambiguous_by_entity: Mapping[str, int] = field(default_factory=dict)

    @property
    def quarantined_source_record_count(self) -> int:
        return sum(self.quarantined_by_entity.values())

    @property
    def warning_curated_row_count(self) -> int:
        return sum(self.warning_by_entity.values())

    @property
    def unresolved_link_count(self) -> int:
        return sum(self.unresolved_by_entity.values())

    @property
    def ambiguous_link_count(self) -> int:
        return sum(self.ambiguous_by_entity.values())


@dataclass(frozen=True)
class KpiResult:
    """Immutable KPI result with evidence and exclusions."""

    kpi_code: str
    kpi_catalog_version: str
    period_start: date
    period_end: date
    data_cutoff_at: datetime
    supplier_id: str | None
    origin_source_id: str | None
    supplier_name: str | None
    currency: str | None
    value: Decimal | None
    numerator: Decimal | None
    denominator: Decimal | None
    eligible_count: int
    excluded_unmeasurable_count: int
    unlinked_count: int
    warning_included_count: int
    evidence_entity_ids: Sequence[str] = field(default_factory=list)
    evidence_truncated: bool = False

    @property
    def is_supplier_scoped(self) -> bool:
        return self.supplier_id is not None

    @property
    def is_currency_scoped(self) -> bool:
        return self.currency is not None


@dataclass(frozen=True)
class SlaEvaluation:
    """SLA case evaluation for a supplier, metric, and period."""

    supplier_id: str
    metric: str
    status: str
    origin_source_id: str | None = None
    supplier_name: str | None = None
    target: Decimal | None = None
    rule_id: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    numerator: Decimal | None = None
    denominator: Decimal | None = None
    eligible_count: int = 0
    exclusion_count: int = 0
    warning_count: int = 0
    evidence_entity_ids: Sequence[str] = field(default_factory=list)
    evidence_truncated: bool = False


@dataclass(frozen=True)
class SlaCoverage:
    """Coverage counts across SLA cases; excluded from the compliance rate."""

    applicable_case_count: int = 0
    compliant_case_count: int = 0
    breach_case_count: int = 0
    unmeasurable_case_count: int = 0
    not_applicable_case_count: int = 0


@dataclass(frozen=True)
class OperationalRiskSummary:
    """Read-only operational risk indicators at cutoff."""

    period_start: date
    period_end: date
    cutoff: datetime
    late_delivery_count: int = 0
    overdue_po_count: int = 0
    sla_breach_count: int = 0
    quarantined_source_record_count: int = 0
    warning_curated_row_count: int = 0
    unresolved_link_count: int = 0
    ambiguous_link_count: int = 0
    late_delivery_evidence: Sequence[str] = field(default_factory=list)
    overdue_po_evidence: Sequence[str] = field(default_factory=list)
    sla_breach_evidence: Sequence[str] = field(default_factory=list)
    quarantined_evidence: Sequence[str] = field(default_factory=list)
    warning_evidence: Sequence[str] = field(default_factory=list)
    unresolved_evidence: Sequence[str] = field(default_factory=list)
    ambiguous_evidence: Sequence[str] = field(default_factory=list)
    late_delivery_evidence_truncated: bool = False
    overdue_po_evidence_truncated: bool = False
    sla_breach_evidence_truncated: bool = False
    quarantined_evidence_truncated: bool = False
    warning_evidence_truncated: bool = False
    unresolved_evidence_truncated: bool = False
    ambiguous_evidence_truncated: bool = False

    @property
    def total_indicators(self) -> int:
        return 7


@dataclass(frozen=True)
class KpiBundle:
    """Bundle of all KPI results and summaries for one period."""

    period_start: date
    period_end: date
    cutoff: datetime
    results: Sequence[KpiResult] = field(default_factory=list)
    sla_evaluations: Sequence[SlaEvaluation] = field(default_factory=list)
    sla_coverage: SlaCoverage | None = None
    data_quality: DataQualitySummary | None = None
    risk_summary: OperationalRiskSummary | None = None
    catalog_version: str = KPI_CATALOG_VERSION
