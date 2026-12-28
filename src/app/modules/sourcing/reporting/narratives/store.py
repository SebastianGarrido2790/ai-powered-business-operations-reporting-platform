"""Narrative submission, completion, and review persistence (SDD 004).

Submission+job are one atomic transaction (mirroring report submission);
completion appends the narrative row including grounding verdict; review
transitions never overwrite generated sections.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Protocol

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.persistence.job_store import JobRecord, JobStore
from app.modules.sourcing.reporting.narratives.schemas import NarrativeOutput
from app.modules.sourcing.reporting.narratives.tables import report_narratives
from app.modules.sourcing.reporting.store import ReportRunStore
from app.modules.sourcing.reporting.tables import report_runs
from app.modules.sourcing.reporting.types import ReportRun

JOB_TYPE = "sourcing.report_narrative_generation"


class NarrativeNotReadyError(ValueError):
    """Report does not exist or is not COMPLETED yet."""


class NarrativeNotFoundError(LookupError):
    """Narrative does not exist for the report."""


class NarrativeReviewError(ValueError):
    """Invalid review transition."""


class _JobStore(Protocol):
    def create_job_in_session(
        self,
        session: Any,
        job_type: str,
        payload: dict[str, Any],
        *,
        idempotency_key: str | None = None,
        correlation_id: str | None = None,
        max_attempts: int = 3,
        scheduled_at: Any = None,
    ) -> JobRecord: ...


class NarrativeStore:
    """PostgreSQL store for report narratives."""

    def __init__(self, engine: Engine, *, job_store: _JobStore | None = None) -> None:
        self._engine = engine
        self._job_store: _JobStore = job_store or JobStore(engine)
        self._runs = ReportRunStore(engine)

    def get_report(self, report_id: uuid.UUID) -> ReportRun | None:
        return self._runs.get(report_id)

    def submit(
        self,
        *,
        report_id: uuid.UUID,
        submitted_by: str,
        idempotency_key: str,
        correlation_id: str | None,
    ) -> tuple[ReportRun, JobRecord | None, uuid.UUID | None, bool]:
        """Enqueue generation idempotently; return (report, job, narrative_id, created).

        A placeholder ``DRAFT`` row is not persisted at submission (the LLM
        call happens in the worker); idempotent resubmission returns the
        latest narrative when one exists by ``(submitted_by, key)``.
        """
        session = Session(self._engine, expire_on_commit=False)
        try:
            with session.begin():
                report_row = (
                    session.execute(sa.select(report_runs).where(report_runs.c.id == report_id))
                    .mappings()
                    .first()
                )
                if report_row is None or report_row["generation_status"] != "COMPLETED":
                    raise NarrativeNotReadyError("report is not completed")
                existing = (
                    session.execute(
                        sa.select(report_narratives).where(
                            report_narratives.c.submitted_by == submitted_by,
                            report_narratives.c.idempotency_key == idempotency_key,
                        )
                    )
                    .mappings()
                    .first()
                )
                if existing is not None:
                    report = self._runs.get(report_id)
                    assert report is not None
                    return report, None, existing["narrative_id"], False
                job = self._job_store.create_job_in_session(
                    session,
                    JOB_TYPE,
                    {
                        "report_id": str(report_id),
                        "submitted_by": submitted_by,
                        "idempotency_key": idempotency_key,
                    },
                    idempotency_key=f"narrative:{submitted_by}:{idempotency_key}",
                    correlation_id=correlation_id,
                )
                report = self._runs.get(report_id)
                assert report is not None
                return report, job, None, True
        finally:
            session.close()

    def next_revision(self, report_id: uuid.UUID) -> int:
        with self._engine.connect() as connection:
            value = connection.execute(
                sa.select(sa.func.max(report_narratives.c.revision_number)).where(
                    report_narratives.c.report_run_id == report_id
                )
            ).scalar_one()
        return 1 if value is None else int(value) + 1

    def record_narrative(
        self,
        *,
        report: ReportRun,
        job_id: uuid.UUID,
        llm_execution_id: uuid.UUID | None,
        correlation_id: str | None,
        submitted_by: str,
        idempotency_key: str,
        prompt_version: str,
        schema_version: str,
        model_id: str,
        fact_sheet_hash: str,
        anomaly_context_status: str,
        output: NarrativeOutput,
        grounding_status: str,
        grounding_errors: list[dict[str, object]],
    ) -> tuple[dict[str, Any], bool]:
        """Append one narrative row; idempotent per ``(submitted_by, key)``."""
        revision = self.next_revision(report.id)
        session = Session(self._engine, expire_on_commit=False)
        try:
            with session.begin():
                existing = (
                    session.execute(
                        sa.select(report_narratives).where(
                            report_narratives.c.submitted_by == submitted_by,
                            report_narratives.c.idempotency_key == idempotency_key,
                        )
                    )
                    .mappings()
                    .first()
                )
                if existing is not None:
                    return dict(existing), False
                narrative_id = uuid.uuid4()
                session.execute(
                    sa.insert(report_narratives).values(
                        narrative_id=narrative_id,
                        report_run_id=report.id,
                        analytics_refresh_run_id=report.data_snapshot.snapshot_id,
                        data_cutoff_at=report.data_snapshot.data_cutoff_at,
                        job_id=job_id,
                        llm_execution_id=llm_execution_id,
                        correlation_id=correlation_id,
                        revision_number=revision,
                        idempotency_key=idempotency_key,
                        submitted_by=submitted_by,
                        prompt_version=prompt_version,
                        schema_version=schema_version,
                        model_id=model_id,
                        fact_sheet_hash=fact_sheet_hash,
                        anomaly_context_status=anomaly_context_status,
                        sections=[
                            {
                                "section": section.section,
                                "claims": [
                                    {"text": c.text, "fact_refs": list(c.fact_refs)}
                                    for c in section.claims
                                ],
                            }
                            for section in output.sections
                        ],
                        cited_facts=sorted(
                            {
                                ref
                                for section in output.sections
                                for c in section.claims
                                for ref in c.fact_refs
                            }
                        ),
                        grounding_status=grounding_status,
                        grounding_errors=list(grounding_errors),
                        ai_generated=True,
                        review_status="DRAFT",
                    )
                )
                row = (
                    session.execute(
                        sa.select(report_narratives).where(
                            report_narratives.c.narrative_id == narrative_id
                        )
                    )
                    .mappings()
                    .one()
                )
                return dict(row), True
        finally:
            session.close()

    def list_for_report(self, report_id: uuid.UUID) -> list[dict[str, Any]]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    sa.select(report_narratives)
                    .where(report_narratives.c.report_run_id == report_id)
                    .order_by(report_narratives.c.revision_number.asc())
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    def latest_for_report(self, report_id: uuid.UUID) -> dict[str, Any] | None:
        rows = self.list_for_report(report_id)
        return rows[-1] if rows else None

    def has_any(self, report_id: uuid.UUID) -> bool:
        return self.latest_for_report(report_id) is not None

    def get(self, narrative_id: uuid.UUID) -> dict[str, Any] | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    sa.select(report_narratives).where(
                        report_narratives.c.narrative_id == narrative_id
                    )
                )
                .mappings()
                .first()
            )
        return dict(row) if row is not None else None

    def apply_review(
        self,
        *,
        report_id: uuid.UUID,
        narrative_id: uuid.UUID,
        action: str,
        reviewed_by: str,
        correlation_id: str | None,
        notes: str | None,
    ) -> dict[str, Any]:
        """``DRAFT → VALIDATED|REJECTED``; FAILED grounding can never validate."""
        if action not in {"VALIDATED", "REJECTED"}:
            raise NarrativeReviewError(f"unsupported review action: {action}")
        session = Session(self._engine, expire_on_commit=False)
        try:
            with session.begin():
                current = (
                    session.execute(
                        sa.select(report_narratives)
                        .where(report_narratives.c.narrative_id == narrative_id)
                        .with_for_update()
                    )
                    .mappings()
                    .first()
                )
                if current is None or current["report_run_id"] != report_id:
                    raise NarrativeNotFoundError("narrative not found for report")
                if current["review_status"] != "DRAFT":
                    raise NarrativeReviewError(
                        f"narrative is {current['review_status']}, not DRAFT"
                    )
                if action == "VALIDATED" and current["grounding_status"] != "PASSED":
                    raise NarrativeReviewError("grounding FAILED narratives cannot be validated")
                session.execute(
                    sa.update(report_narratives)
                    .where(report_narratives.c.narrative_id == narrative_id)
                    .values(
                        review_status=action,
                        reviewed_by=reviewed_by,
                        reviewed_at=datetime.now(UTC),
                        review_correlation_id=correlation_id,
                        review_notes=notes,
                    )
                )
                row = (
                    session.execute(
                        sa.select(report_narratives).where(
                            report_narratives.c.narrative_id == narrative_id
                        )
                    )
                    .mappings()
                    .one()
                )
                return dict(row)
        finally:
            session.close()


__all__ = [
    "JOB_TYPE",
    "NarrativeNotFoundError",
    "NarrativeNotReadyError",
    "NarrativeReviewError",
    "NarrativeStore",
]
