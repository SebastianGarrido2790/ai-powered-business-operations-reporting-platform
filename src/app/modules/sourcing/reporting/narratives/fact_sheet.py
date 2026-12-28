"""Deterministic fact-sheet builder (SDD 004 FR-RN-02/03, D-07.1).

Facts come exclusively from the immutable ``report_runs`` snapshot plus
optional read-only M4 anomaly signals. Display variants (ratio/percentage)
are pre-computed in Python — the LLM never calculates.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from app.modules.sourcing.anomaly_runtime.read_store import AnomalyReadStore
from app.modules.sourcing.reporting.types import ReportRun

MAX_FACTS = 200
MAX_ANOMALY_CONTEXT = 25


class FactSheet:
    """Closed, hashed fact sheet handed to the LLM and the verifier."""

    def __init__(
        self,
        *,
        facts: dict[str, Any],
        anomaly_context: dict[str, Any] | None,
        anomaly_context_status: str,
        fact_sheet_hash: str,
    ) -> None:
        self.facts = facts
        self.anomaly_context = anomaly_context
        self.anomaly_context_status = anomaly_context_status
        self.fact_sheet_hash = fact_sheet_hash

    def payload(self) -> dict[str, Any]:
        """JSON-safe fact sheet for the prompt (fact keys + values only)."""
        return {
            "facts": self.facts,
            "anomaly_context": self.anomaly_context,
            "anomaly_context_status": self.anomaly_context_status,
        }


def _decimal(value: object) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _display_variants(value: object) -> list[str]:
    """Pre-computed allowed renderings of a numeric fact (FR-RN-02)."""
    dec = _decimal(value)
    if dec is None:
        return [str(value)]
    variants = {format(dec.normalize(), "f")}
    if Decimal(0) <= dec <= Decimal(1):
        pct = (dec * Decimal(100)).normalize()
        variants.add(f"{format(pct, 'f')}%")
        variants.add(f"{dec * Decimal(100):.1f}%")
        variants.add(f"{dec * Decimal(100):.2f}%")
    if dec == dec.to_integral_value():
        variants.add(f"{int(dec):,}")
    return sorted(variants)


def _flatten(prefix: str, value: Any, out: dict[str, Any]) -> None:
    if len(out) >= MAX_FACTS:
        return
    if isinstance(value, Mapping):
        for key in sorted(value, key=str):
            _flatten(f"{prefix}.{key}" if prefix else str(key), value[key], out)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _flatten(f"{prefix}[{index}]", item, out)
    elif value is not None and not isinstance(value, bool):
        out[prefix] = value


def build_fact_sheet(
    report: ReportRun,
    *,
    anomaly_store: AnomalyReadStore | None = None,
) -> FactSheet:
    """Assemble the closed fact sheet for one completed report run."""
    facts: dict[str, Any] = {}
    snapshot: dict[str, Any] = {
        "report_type": report.report_type.value,
        "period_start": report.period.period_start.isoformat(),
        "period_end": report.period.period_end.isoformat(),
        "supplier_id": str(report.supplier_id) if report.supplier_id else None,
        "kpi_catalog_version": report.data_snapshot.kpi_catalog_version,
        "sla_catalog_version": report.data_snapshot.sla_catalog_version,
        "data_cutoff_at": report.data_snapshot.data_cutoff_at.isoformat(),
        "analytics_refresh_run_id": str(report.data_snapshot.snapshot_id),
    }
    _flatten("report", snapshot, facts)
    if report.kpi_snapshot:
        _flatten("kpi_snapshot", report.kpi_snapshot, facts)
    if report.risk_summary:
        _flatten("risk_summary", report.risk_summary, facts)
    if report.evidence_refs:
        _flatten("evidence_refs", report.evidence_refs, facts)

    anomaly_context: dict[str, Any] | None = None
    anomaly_status = "unavailable"
    if anomaly_store is not None:
        months = _months_between(report.period.period_start, report.period.period_end)
        signals: list[dict[str, Any]] = []
        for period_from, period_to in months:
            signals.extend(
                anomaly_store.list_signals(
                    supplier_id=report.supplier_id,
                    period_from=period_from,
                    period_to=period_to,
                    limit=MAX_ANOMALY_CONTEXT,
                    offset=0,
                )
            )
        visible = [s for s in signals if not s.get("suppressed")][:MAX_ANOMALY_CONTEXT]
        if visible:
            anomaly_context = {
                "detection_method": "deterministic",
                "ml_model_active": False,
                "signals": [
                    {
                        "use_case": str(s.get("use_case")),
                        "entity_type": str(s.get("entity_type")),
                        "classification": str(s.get("classification")),
                        "severity": str(s.get("severity")),
                        "detection_period": str(s.get("detection_period")),
                    }
                    for s in visible
                ],
            }
            anomaly_status = "included"

    fact_sheet = FactSheet(
        facts=facts,
        anomaly_context=anomaly_context,
        anomaly_context_status=anomaly_status,
        fact_sheet_hash="",
    )
    canonical = json.dumps(fact_sheet.payload(), sort_keys=True, ensure_ascii=False)
    fact_sheet.fact_sheet_hash = "sha256:" + hashlib.sha256(canonical.encode()).hexdigest()
    return fact_sheet


def _months_between(start: date, end: date) -> list[tuple[date, date]]:
    months: list[tuple[date, date]] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append((date(year, month, 1), date(year, month, 1)))
        month += 1
        if month > 12:
            month, year = 1, year + 1
    return months


def allowed_tokens_for(fact_sheet: FactSheet, fact_refs: Sequence[str]) -> set[str]:
    """Allowed claim tokens from declared facts (+ display variants)."""
    allowed: set[str] = set()
    for ref in fact_refs:
        if ref not in fact_sheet.facts:
            continue
        for variant in _display_variants(fact_sheet.facts[ref]):
            allowed.add(variant)
            allowed.add(variant.replace(",", ""))
        allowed.add(str(fact_sheet.facts[ref]))
    return allowed


__all__ = [
    "FactSheet",
    "allowed_tokens_for",
    "build_fact_sheet",
]
