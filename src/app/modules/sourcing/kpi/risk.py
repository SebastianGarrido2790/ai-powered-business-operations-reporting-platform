"""Operational risk summary — read-only indicators at cutoff.

Governed by:
- M3-D05.2: read-only operational risk indicators only.
- INV-006: analytical outputs never write back to curated state.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime

from .types import OperationalRiskSummary

EVIDENCE_CAP = 100


def _bounded(ids: Sequence[str]) -> tuple[list[str], bool]:
    ordered = sorted(set(ids))
    return ordered[:EVIDENCE_CAP], len(ordered) > EVIDENCE_CAP


def assemble_risk_summary(
    *,
    period_start: date,
    period_end: date,
    cutoff: datetime,
    late_delivery_count: int,
    overdue_po_count: int,
    sla_breach_count: int,
    quarantined_source_record_count: int,
    warning_curated_row_count: int,
    unresolved_link_count: int,
    ambiguous_link_count: int,
    late_delivery_evidence: Sequence[str] = (),
    overdue_po_evidence: Sequence[str] = (),
    sla_breach_evidence: Sequence[str] = (),
    quarantined_evidence: Sequence[str] = (),
    warning_evidence: Sequence[str] = (),
    unresolved_evidence: Sequence[str] = (),
    ambiguous_evidence: Sequence[str] = (),
) -> OperationalRiskSummary:
    """Construct a read-only OperationalRiskSummary for the period and cutoff."""
    late_delivery_ids, late_delivery_truncated = _bounded(late_delivery_evidence)
    overdue_po_ids, overdue_po_truncated = _bounded(overdue_po_evidence)
    sla_breach_ids, sla_breach_truncated = _bounded(sla_breach_evidence)
    quarantined_ids, quarantined_truncated = _bounded(quarantined_evidence)
    warning_ids, warning_truncated = _bounded(warning_evidence)
    unresolved_ids, unresolved_truncated = _bounded(unresolved_evidence)
    ambiguous_ids, ambiguous_truncated = _bounded(ambiguous_evidence)

    return OperationalRiskSummary(
        period_start=period_start,
        period_end=period_end,
        cutoff=cutoff,
        late_delivery_count=late_delivery_count,
        overdue_po_count=overdue_po_count,
        sla_breach_count=sla_breach_count,
        quarantined_source_record_count=quarantined_source_record_count,
        warning_curated_row_count=warning_curated_row_count,
        unresolved_link_count=unresolved_link_count,
        ambiguous_link_count=ambiguous_link_count,
        late_delivery_evidence=late_delivery_ids,
        overdue_po_evidence=overdue_po_ids,
        sla_breach_evidence=sla_breach_ids,
        quarantined_evidence=quarantined_ids,
        warning_evidence=warning_ids,
        unresolved_evidence=unresolved_ids,
        ambiguous_evidence=ambiguous_ids,
        late_delivery_evidence_truncated=late_delivery_truncated,
        overdue_po_evidence_truncated=overdue_po_truncated,
        sla_breach_evidence_truncated=sla_breach_truncated,
        quarantined_evidence_truncated=quarantined_truncated,
        warning_evidence_truncated=warning_truncated,
        unresolved_evidence_truncated=unresolved_truncated,
        ambiguous_evidence_truncated=ambiguous_truncated,
    )
