"""Executive report validation and publication transition."""

from __future__ import annotations

import uuid
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy.engine import CursorResult, Engine
from sqlalchemy.orm import Session

from app.core.reporting import PublicationStatus

from .narratives.tables import report_narratives
from .store import ReportRunStore, ReportTransitionRejected
from .tables import report_runs
from .types import ReportRun, ReportType


class PublicationService:
    """Validate a completed executive draft before publication.

    `validated_by` must be the authenticated actor identity supplied by the
    application boundary. SDD 005 owns authentication and authorization.
    """

    def __init__(self, engine: Engine, *, run_store: ReportRunStore | None = None) -> None:
        self._engine = engine
        self._run_store = run_store or ReportRunStore(engine)

    def validate_executive_report(
        self,
        report_id: uuid.UUID,
        *,
        validated_by: str,
        target_status: PublicationStatus | str,
        notes: str | None = None,
        correlation_id: str | None = None,
    ) -> ReportRun:
        actor = validated_by.strip()
        if not actor or len(actor) > 255:
            raise ReportTransitionRejected("A valid validator identity is required.")
        if correlation_id is not None and (not correlation_id.strip() or len(correlation_id) > 100):
            raise ReportTransitionRejected("Invalid validation correlation identifier.")
        try:
            target = (
                target_status
                if isinstance(target_status, PublicationStatus)
                else PublicationStatus(target_status)
            )
        except ValueError as exc:
            raise ReportTransitionRejected("Unsupported publication status.") from exc
        if target not in (PublicationStatus.VALIDATED, PublicationStatus.PUBLISHED):
            raise ReportTransitionRejected("Executive reports can only be validated or published.")

        with Session(self._engine, expire_on_commit=False) as session, session.begin():
            # M5 D-07.2 gate: only when a narrative is attached. Narrative-free
            # reports preserve exact M3 behavior below.
            latest_narrative = (
                session.execute(
                    sa.select(
                        report_narratives.c.grounding_status,
                        report_narratives.c.review_status,
                    )
                    .where(report_narratives.c.report_run_id == report_id)
                    .order_by(report_narratives.c.revision_number.desc())
                    .limit(1)
                )
                .mappings()
                .first()
            )
            if latest_narrative is not None:
                if (
                    latest_narrative["grounding_status"] != "PASSED"
                    or latest_narrative["review_status"] != "VALIDATED"
                ):
                    raise ReportTransitionRejected(
                        "Executive publication blocked: attached narrative is not "
                        "grounding-PASSED and VALIDATED."
                    )
                if target is PublicationStatus.PUBLISHED:
                    raise ReportTransitionRejected(
                        "Executive reports with narratives must follow "
                        "DRAFT -> VALIDATED -> PUBLISHED."
                    )
            result = cast(
                CursorResult[Any],
                session.execute(
                    sa.update(report_runs)
                    .where(
                        report_runs.c.id == report_id,
                        report_runs.c.report_type == ReportType.MONTHLY_EXECUTIVE_SUMMARY.value,
                        report_runs.c.generation_status == "COMPLETED",
                        report_runs.c.publication_status == PublicationStatus.DRAFT.value,
                    )
                    .values(
                        publication_status=target.value,
                        validated_by=actor,
                        validated_at=sa.func.now(),
                        validation_correlation_id=correlation_id,
                        validation_notes=notes,
                        updated_at=sa.func.now(),
                    )
                ),
            )
            if result.rowcount != 1:
                raise ReportTransitionRejected(
                    "Only a completed monthly executive draft can be validated."
                )

        report = self._run_store.get(report_id)
        if report is None:
            raise ReportTransitionRejected("Report disappeared during publication.")
        return report


__all__ = ["PublicationService"]
