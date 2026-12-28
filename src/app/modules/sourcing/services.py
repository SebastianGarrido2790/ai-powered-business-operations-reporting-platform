"""Sourcing module runtime services container.

Governed by:
- SDD 002 §1.5: cached SourcingServices on app.state constructed once per process.
- SDD 006 §1.2: the cache is extended additively with the record store, the
  entity store, and the acquisition service.
- INV-004: typed module contracts and boundaries.
"""

from typing import Protocol, cast

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.connectors import DataConnector
from app.core.persistence.job_store import JobStore
from app.modules.sourcing.acquisition.files import FileAcquisitionService
from app.modules.sourcing.analytics.read_store import AnalyticsReadStore
from app.modules.sourcing.analytics.submission import (
    AnalyticsRefreshJobStore,
    AnalyticsRefreshSubmissionService,
)
from app.modules.sourcing.anomaly_runtime.read_store import AnomalyReadStore
from app.modules.sourcing.anomaly_runtime.submission import (
    AnomalyDetectionJobStore,
    AnomalyDetectionSubmissionService,
)
from app.modules.sourcing.communications.store import CommunicationStore
from app.modules.sourcing.config.sources import SecretResolver, SourceDefinition, SourceRegistry
from app.modules.sourcing.ingestion.submission import (
    JobSubmissionStore,
    LandingStore,
    SourcingSubmissionService,
)
from app.modules.sourcing.persistence import (
    PostgresSourcingEntityStore,
    PostgresSourcingRecordStore,
    PostgresSourcingRunStore,
    SourcingEntityStore,
    SourcingRecordStore,
    SourcingRunStore,
)
from app.modules.sourcing.reporting import (
    PublicationService,
    ReportProjectionService,
    ReportRunStore,
    ReportSubmissionService,
)
from app.modules.sourcing.reporting.narratives.store import NarrativeStore
from app.modules.sourcing.reporting.service import ReportJobStore


class SourcingModuleProtocol(Protocol):
    """Structural view of the sourcing module contract needed by services."""

    @property
    def source_registry(self) -> SourceRegistry | None: ...

    @property
    def landing_store(self) -> LandingStore | None: ...

    def resolve_connector(self, source_id: str) -> DataConnector: ...

    def resolve_source_definition(self, source_id: str) -> SourceDefinition: ...


class SourcingServices:
    """Runtime service container for Sourcing module API routes."""

    def __init__(
        self,
        engine: Engine,
        job_store: JobSubmissionStore | None,
        module: SourcingModuleProtocol,
        *,
        run_store: SourcingRunStore | None = None,
        record_store: SourcingRecordStore | None = None,
        entity_store: SourcingEntityStore | None = None,
        acquisition: FileAcquisitionService | None = None,
        submission_service: SourcingSubmissionService | None = None,
        analytics_store: AnalyticsReadStore | None = None,
        analytics_refresh_submission_service: AnalyticsRefreshSubmissionService | None = None,
        report_run_store: ReportRunStore | None = None,
        report_submission_service: ReportSubmissionService | None = None,
        publication_service: PublicationService | None = None,
        report_projection_service: ReportProjectionService | None = None,
        anomaly_read_store: AnomalyReadStore | None = None,
        anomaly_detection_submission_service: AnomalyDetectionSubmissionService | None = None,
        communication_store: CommunicationStore | None = None,
        narrative_store: NarrativeStore | None = None,
    ) -> None:
        self.engine = engine
        self.job_store: JobSubmissionStore = job_store or JobStore(engine)
        self.run_store: SourcingRunStore = run_store or PostgresSourcingRunStore(engine)
        self.record_store: SourcingRecordStore = record_store or PostgresSourcingRecordStore(engine)
        self.entity_store: SourcingEntityStore = entity_store or PostgresSourcingEntityStore(engine)
        self.source_registry = module.source_registry or SourceRegistry([])
        self.secret_resolver = SecretResolver()
        self.landing_store = module.landing_store
        self.acquisition: FileAcquisitionService | None = acquisition
        if self.acquisition is None and isinstance(module.landing_store, FileAcquisitionService):
            self.acquisition = module.landing_store

        self.submission_service = submission_service or SourcingSubmissionService(
            run_store=self.run_store,
            job_store=self.job_store,
            session_factory=lambda: Session(engine, expire_on_commit=False),
            source_registry=self.source_registry,
            secret_resolver=self.secret_resolver,
            landing_store=self.landing_store,
        )
        self.analytics_store = analytics_store or AnalyticsReadStore(engine)
        self.analytics_refresh_submission_service = (
            analytics_refresh_submission_service
            or AnalyticsRefreshSubmissionService(cast(AnalyticsRefreshJobStore, self.job_store))
        )
        self.report_run_store = report_run_store or ReportRunStore(engine)
        self.report_submission_service = report_submission_service or ReportSubmissionService(
            engine,
            job_store=cast(ReportJobStore, self.job_store),
            run_store=self.report_run_store,
        )
        self.publication_service = publication_service or PublicationService(
            engine,
            run_store=self.report_run_store,
        )
        self.report_projection_service = report_projection_service or ReportProjectionService()
        self.anomaly_read_store = anomaly_read_store or AnomalyReadStore(engine)
        self.anomaly_detection_submission_service = (
            anomaly_detection_submission_service
            or AnomalyDetectionSubmissionService(cast(AnomalyDetectionJobStore, self.job_store))
        )
        self.communication_store = communication_store or CommunicationStore(
            engine, job_store=cast(JobStore, self.job_store)
        )
        self.narrative_store = narrative_store or NarrativeStore(
            engine, job_store=cast(JobStore, self.job_store)
        )
