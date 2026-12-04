"""Deterministic export projections from immutable report snapshots."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from io import StringIO
from typing import Any
from uuid import UUID

from app.modules.sourcing.reporting.types import ReportGenerationStatus, ReportRun


class ReportProjectionError(ValueError):
    """A report snapshot cannot be projected into the requested format."""


class ReportProjectionService:
    """Pure JSON and CSV transformations over stored report content."""

    def to_json(self, report_run: ReportRun) -> bytes:
        self._require_completed(report_run)
        envelope = {
            "report_id": str(report_run.id),
            "report_type": report_run.report_type.value,
            "revision_number": report_run.revision_number,
            "period": {
                "period_start": report_run.period.period_start.isoformat(),
                "period_end": report_run.period.period_end.isoformat(),
                "cadence": report_run.period.cadence.value,
            },
            "data_snapshot": {
                "snapshot_id": str(report_run.data_snapshot.snapshot_id),
                "data_cutoff_at": report_run.data_snapshot.data_cutoff_at.isoformat(),
                "kpi_catalog_version": report_run.data_snapshot.kpi_catalog_version,
                "sla_catalog_version": report_run.data_snapshot.sla_catalog_version,
            },
            "publication_status": report_run.publication_status.value,
            "validation_correlation_id": report_run.validation_correlation_id,
            "kpi_snapshot": report_run.kpi_snapshot,
            "risk_summary": report_run.risk_summary,
            "evidence_refs": report_run.evidence_refs,
        }
        try:
            content = json.dumps(
                envelope,
                ensure_ascii=False,
                allow_nan=False,
                indent=2,
                sort_keys=True,
                default=_json_default,
            )
        except (TypeError, ValueError) as exc:
            raise ReportProjectionError("Stored report snapshot is not JSON serializable.") from exc
        return (content + "\n").encode("utf-8")

    def to_csv(self, report_run: ReportRun) -> bytes:
        self._require_completed(report_run)
        kpis = report_run.kpi_snapshot.get("kpis") if report_run.kpi_snapshot else None
        if not isinstance(kpis, list):
            raise ReportProjectionError("Stored report snapshot has no KPI row list.")

        fieldnames = (
            "kpi_code",
            "supplier_name",
            "currency",
            "period_start",
            "period_end",
            "value",
            "numerator",
            "denominator",
            "eligible_count",
            "warning_count",
        )
        stream = StringIO(newline="")
        writer = csv.DictWriter(
            stream,
            fieldnames=fieldnames,
            extrasaction="ignore",
            lineterminator="\n",
        )
        writer.writeheader()
        for row in kpis:
            if not isinstance(row, dict):
                raise ReportProjectionError("KPI snapshot row must be an object.")
            writer.writerow(
                {
                    key: _csv_value(row.get(key), untrusted_text=(key == "supplier_name"))
                    for key in fieldnames
                }
            )
        return stream.getvalue().encode("utf-8")

    @staticmethod
    def _require_completed(report_run: ReportRun) -> None:
        if report_run.generation_status is not ReportGenerationStatus.COMPLETED:
            raise ReportProjectionError("Only completed reports can be exported.")
        if report_run.kpi_snapshot is None or report_run.risk_summary is None:
            raise ReportProjectionError("Completed report snapshot is incomplete.")


def _json_default(value: Any) -> str:
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    raise TypeError(f"Unsupported snapshot value: {type(value).__name__}")


def _csv_value(value: Any, *, untrusted_text: bool = False) -> str | int | None:
    if value is None:
        return None
    if isinstance(value, (str, int)):
        if isinstance(value, str) and untrusted_text and _formula_like(value):
            return "'" + value
        return value
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    raise ReportProjectionError("KPI CSV field has an unsupported value.")


def _formula_like(value: str) -> bool:
    """Detect spreadsheet formula prefixes, including leading whitespace."""
    return value.lstrip(" \t\r\n\u0000\ufeff").startswith(("=", "+", "-", "@"))


__all__ = ["ReportProjectionError", "ReportProjectionService"]
