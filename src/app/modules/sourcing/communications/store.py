"""Communication persistence: submission, assessments, review (FR-CI-01/07/08).

Raw messages are immutable; assessments are append-only; review never
overwrites AI output. This store never writes curated ERP tables.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.persistence.job_store import JobRecord, JobStore
from app.modules.sourcing.communications.schemas import CommunicationExtractionOutput
from app.modules.sourcing.communications.tables import (
    message_ai_assessments,
    supplier_messages,
)

JOB_TYPE = "sourcing.message_processing"


class MessageConflictError(ValueError):
    """Same external ID submitted with different content (HTTP 409)."""


class AssessmentNotFoundError(LookupError):
    """Assessment (or its parent message) does not exist."""


class ReviewTransitionError(ValueError):
    """Review attempted from a non-reviewable state."""


def content_sha256(body: str) -> str:
    """SHA-256 hex digest of the exact submitted body (idempotency key material)."""
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class CommunicationStore:
    """PostgreSQL store for supplier messages and AI assessments."""

    def __init__(self, engine: Engine, *, job_store: JobStore | None = None) -> None:
        self._engine = engine
        self._job_store = job_store or JobStore(engine)

    # -- submission ---------------------------------------------------------
    def submit(
        self,
        *,
        source_id: str,
        external_message_id: str,
        body: str,
        subject: str | None,
        sender_identifier: str | None,
        received_at: datetime | None,
        data_origin: str,
        submitted_by: str,
        correlation_id: str | None,
    ) -> tuple[dict[str, Any], JobRecord | None, bool]:
        """Persist message + job atomically; return ``(message, job, created)``.

        Duplicate ``(source_id, external_message_id)`` with identical hash
        returns the existing message with ``job=None``; conflicting hash
        raises :class:`MessageConflictError`.
        """
        digest = content_sha256(body)
        session = Session(self._engine, expire_on_commit=False)
        try:
            with session.begin():
                existing = (
                    session.execute(
                        sa.select(supplier_messages).where(
                            supplier_messages.c.source_id == source_id,
                            supplier_messages.c.external_message_id == external_message_id,
                        )
                    )
                    .mappings()
                    .first()
                )
                if existing is not None:
                    if existing["content_sha256"] != digest:
                        raise MessageConflictError(
                            "external_message_id already exists with different content"
                        )
                    return dict(existing), None, False
                message_id = uuid.uuid4()
                session.execute(
                    sa.insert(supplier_messages).values(
                        message_id=message_id,
                        source_id=source_id,
                        external_message_id=external_message_id,
                        content_sha256=digest,
                        received_at=received_at or datetime.now(UTC),
                        sender_identifier=sender_identifier,
                        subject=subject,
                        body=body,
                        data_origin=data_origin,
                        submitted_by=submitted_by,
                        correlation_id=correlation_id,
                    )
                )
                job = self._job_store.create_job_in_session(
                    session,
                    JOB_TYPE,
                    {"message_id": str(message_id)},
                    correlation_id=correlation_id,
                )
                row = (
                    session.execute(
                        sa.select(supplier_messages).where(
                            supplier_messages.c.message_id == message_id
                        )
                    )
                    .mappings()
                    .one()
                )
                return dict(row), job, True
        finally:
            session.close()

    # -- reads --------------------------------------------------------------
    def get_message(self, message_id: uuid.UUID) -> dict[str, Any] | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    sa.select(supplier_messages).where(supplier_messages.c.message_id == message_id)
                )
                .mappings()
                .first()
            )
        return dict(row) if row is not None else None

    def list_messages(
        self, *, limit: int = 50, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        with self._engine.connect() as connection:
            total = connection.execute(
                sa.select(sa.func.count()).select_from(supplier_messages)
            ).scalar_one()
            rows = (
                connection.execute(
                    sa.select(supplier_messages)
                    .order_by(supplier_messages.c.created_at.desc())
                    .limit(limit)
                    .offset(offset)
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows], int(total)

    def get_assessment(self, assessment_id: uuid.UUID) -> dict[str, Any] | None:
        with self._engine.connect() as connection:
            row = (
                connection.execute(
                    sa.select(message_ai_assessments).where(
                        message_ai_assessments.c.assessment_id == assessment_id
                    )
                )
                .mappings()
                .first()
            )
        return dict(row) if row is not None else None

    def list_assessments(self, message_id: uuid.UUID) -> list[dict[str, Any]]:
        with self._engine.connect() as connection:
            rows = (
                connection.execute(
                    sa.select(message_ai_assessments)
                    .where(message_ai_assessments.c.message_id == message_id)
                    .order_by(message_ai_assessments.c.created_at.asc())
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    # -- assessment persistence (worker) -----------------------------------
    def record_assessment(
        self,
        *,
        message_id: uuid.UUID,
        job_id: uuid.UUID,
        llm_execution_id: uuid.UUID | None,
        correlation_id: str | None,
        prompt_version: str,
        schema_version: str,
        model_id: str,
        output: CommunicationExtractionOutput,
        entity_resolution: dict[str, object],
        validation: dict[str, object],
        requires_review: bool,
        review_reasons: list[str],
    ) -> tuple[dict[str, Any], bool]:
        """Append one assessment; idempotent per ``(message_id, job_id)``."""
        session = Session(self._engine, expire_on_commit=False)
        try:
            with session.begin():
                existing = (
                    session.execute(
                        sa.select(message_ai_assessments).where(
                            message_ai_assessments.c.message_id == message_id,
                            message_ai_assessments.c.job_id == job_id,
                        )
                    )
                    .mappings()
                    .first()
                )
                if existing is not None:
                    return dict(existing), False
                extracted = output.model_dump(mode="json")
                extracted.pop("evidence_spans", None)
                extracted.pop("advisory_confidence", None)
                assessment_id = uuid.uuid4()
                session.execute(
                    sa.insert(message_ai_assessments).values(
                        assessment_id=assessment_id,
                        message_id=message_id,
                        job_id=job_id,
                        llm_execution_id=llm_execution_id,
                        correlation_id=correlation_id,
                        prompt_version=prompt_version,
                        schema_version=schema_version,
                        model_id=model_id,
                        intent=output.intent.value,
                        suggested_urgency=output.suggested_urgency.value,
                        advisory_confidence=(
                            Decimal(str(output.advisory_confidence))
                            if output.advisory_confidence is not None
                            else None
                        ),
                        extracted_fields=extracted,
                        evidence_spans=list(output.evidence_spans),
                        entity_resolution=entity_resolution,
                        validation_checks=validation,
                        requires_review=requires_review,
                        review_reasons=list(review_reasons),
                        review_status="PENDING_REVIEW" if requires_review else "NOT_REQUIRED",
                    )
                )
                row = (
                    session.execute(
                        sa.select(message_ai_assessments).where(
                            message_ai_assessments.c.assessment_id == assessment_id
                        )
                    )
                    .mappings()
                    .one()
                )
                return dict(row), True
        finally:
            session.close()

    # -- human review --------------------------------------------------------
    def apply_review(
        self,
        *,
        message_id: uuid.UUID,
        assessment_id: uuid.UUID,
        action: str,
        reviewed_by: str,
        correlation_id: str | None,
        notes: str | None,
        corrected_payload: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Transition ``PENDING_REVIEW`` assessment; AI columns stay immutable."""
        if action not in {"APPROVED", "REJECTED", "CORRECTED"}:
            raise ReviewTransitionError(f"unsupported review action: {action}")
        session = Session(self._engine, expire_on_commit=False)
        try:
            with session.begin():
                current = (
                    session.execute(
                        sa.select(message_ai_assessments)
                        .where(message_ai_assessments.c.assessment_id == assessment_id)
                        .with_for_update()
                    )
                    .mappings()
                    .first()
                )
                if current is None or current["message_id"] != message_id:
                    raise AssessmentNotFoundError("assessment not found for message")
                if current["review_status"] != "PENDING_REVIEW":
                    raise ReviewTransitionError(
                        f"assessment is {current['review_status']}, not PENDING_REVIEW"
                    )
                session.execute(
                    sa.update(message_ai_assessments)
                    .where(message_ai_assessments.c.assessment_id == assessment_id)
                    .values(
                        review_status=action,
                        reviewed_by=reviewed_by,
                        reviewed_at=datetime.now(UTC),
                        review_correlation_id=correlation_id,
                        review_notes=notes,
                        corrected_payload=corrected_payload if action == "CORRECTED" else None,
                    )
                )
                row = (
                    session.execute(
                        sa.select(message_ai_assessments).where(
                            message_ai_assessments.c.assessment_id == assessment_id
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
    "AssessmentNotFoundError",
    "CommunicationStore",
    "MessageConflictError",
    "ReviewTransitionError",
    "content_sha256",
]
