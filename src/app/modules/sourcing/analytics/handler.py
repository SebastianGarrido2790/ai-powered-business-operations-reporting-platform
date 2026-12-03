"""`sourcing.analytics_refresh` worker handler.

Governed by:
- SDD 003 §7: cutoff capture, catalog lineage, atomic rebuild, lock, duplicate
  claim handling, budget, and failure mapping.
- M3-D04.1: one bounded full rebuild per refresh.
- INV-008: handler runs outside database transactions and never updates the
  platform job; run lifecycle writes are the store's responsibility.
- SDD 002: KPI, SLA, and derived-field rules are consumed, never re-implemented.
"""

from __future__ import annotations

import calendar
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any, Final

from sqlalchemy.exc import SQLAlchemyError

from app.core.logging import get_logger
from app.core.persistence.job_store import JobClaim
from app.modules.sourcing.config.slas import SlaCatalog, SlaConfigError
from app.modules.sourcing.kpi import (
    KPI_CATALOG_VERSION,
    KpiBundle,
    KpiContractError,
    Period,
    evaluate,
)
from app.workers.dispatcher import PermanentJobError, TransientJobError

from .inputs import CuratedInputs
from .rows import build_snapshot_rows
from .store import (
    PostgresAnalyticsStore,
    RefreshAlreadyRunning,
    RefreshAlreadySucceeded,
    RefreshLockUnavailable,
)

logger = get_logger("app.modules.sourcing.analytics.handler")

_ERROR_CONTRACT: Final[str] = "ANALYTICS_CONTRACT"
_ERROR_SLA_CONFIG: Final[str] = "ANALYTICS_SLA_CONFIG_INVALID"
_ERROR_LOCKED: Final[str] = "ANALYTICS_REFRESH_LOCKED"
_ERROR_BUDGET: Final[str] = "ANALYTICS_BUDGET_EXCEEDED"
_ERROR_DATABASE: Final[str] = "ANALYTICS_DATABASE_UNAVAILABLE"
_ERROR_INTERNAL: Final[str] = "ANALYTICS_INTERNAL"


class AnalyticsBudgetExceeded(Exception):
    """The rebuild exceeded the configured wall-clock budget."""


class _Budget:
    def __init__(self, seconds: int) -> None:
        self._deadline = time.monotonic() + seconds

    def check(self) -> None:
        if time.monotonic() > self._deadline:
            raise AnalyticsBudgetExceeded("Analytics refresh budget exceeded.")


class AnalyticsRefreshHandler:
    """Callable job handler registered as `sourcing.analytics_refresh`."""

    def __init__(
        self,
        *,
        store: PostgresAnalyticsStore,
        sla_catalog: SlaCatalog | None,
        read_inputs: Callable[[], CuratedInputs],
        budget_seconds: int = 240,
    ) -> None:
        self._store = store
        self._sla_catalog = sla_catalog
        self._read_inputs = read_inputs
        self._budget_seconds = budget_seconds

    def __call__(self, claim: JobClaim) -> dict[str, Any]:
        existing = self._store.find_succeeded(claim.job_id)
        if existing is not None:
            return existing

        if self._sla_catalog is None:
            raise PermanentJobError(_ERROR_SLA_CONFIG)

        cutoff = _resolve_cutoff(claim.payload, self._store.read_cutoff)
        self._store.abandon_stale_runs()
        watermark = self._store.read_watermark()

        started = time.monotonic()
        budget = _Budget(self._budget_seconds)
        run_id: uuid.UUID | None = None
        try:
            run_id = self._store.start_run(
                job_id=claim.job_id,
                cutoff=cutoff,
                watermark=watermark,
                kpi_catalog_version=KPI_CATALOG_VERSION,
                sla_catalog_version=self._sla_catalog.resolved_version,
                sla_config_hash=self._sla_catalog.catalog_hash,
            )

            inputs = self._read_inputs()
            monthly, cumulative = _evaluate_periods(
                inputs,
                cutoff=cutoff,
                catalog=self._sla_catalog,
            )
            rows = build_snapshot_rows(
                snapshot=inputs.snapshot,
                numbers=inputs.numbers,
                quarantined_records=inputs.quarantined_records,
                catalog=self._sla_catalog,
                refresh_run_id=run_id,
                cutoff=cutoff,
                monthly=monthly,
                cumulative=cumulative,
            )
            counts = self._store.replace_snapshot(
                run_id,
                cutoff,
                rows,
                budget_check=budget.check,
            )
            self._store.finish_run(
                run_id,
                status="SUCCEEDED",
                duration_ms=int((time.monotonic() - started) * 1000),
                row_counts=counts,
            )
        except RefreshAlreadySucceeded:
            summary = self._store.find_succeeded(claim.job_id)
            if summary is not None:
                return summary
            raise PermanentJobError(_ERROR_INTERNAL) from None
        except RefreshAlreadyRunning as exc:
            raise TransientJobError(_ERROR_LOCKED) from exc
        except RefreshLockUnavailable as exc:
            _finish_failed(self._store, run_id, _ERROR_LOCKED, started)
            raise TransientJobError(_ERROR_LOCKED) from exc
        except AnalyticsBudgetExceeded as exc:
            _finish_failed(self._store, run_id, _ERROR_BUDGET, started)
            raise TransientJobError(_ERROR_BUDGET) from exc
        except SlaConfigError as exc:
            _finish_failed(self._store, run_id, _ERROR_SLA_CONFIG, started)
            raise PermanentJobError(_ERROR_SLA_CONFIG) from exc
        except KpiContractError as exc:
            _finish_failed(self._store, run_id, _ERROR_CONTRACT, started)
            raise PermanentJobError(_ERROR_CONTRACT) from exc
        except SQLAlchemyError as exc:
            _finish_failed(self._store, run_id, _ERROR_DATABASE, started)
            raise TransientJobError(_ERROR_DATABASE) from exc
        except Exception as exc:  # pragma: no cover - defensive worker guard
            _finish_failed(self._store, run_id, _ERROR_INTERNAL, started)
            raise PermanentJobError(_ERROR_INTERNAL) from exc

        summary = self._store.find_succeeded(claim.job_id)
        if summary is None:
            raise PermanentJobError(_ERROR_INTERNAL)
        logger.info(
            "analytics_refresh_succeeded",
            refresh_run_id=str(run_id),
            job_id=str(claim.job_id),
            row_counts=summary.get("row_counts", {}),
        )
        return summary


def _evaluate_periods(
    inputs: CuratedInputs,
    *,
    cutoff: datetime,
    catalog: SlaCatalog,
) -> tuple[list[KpiBundle], KpiBundle]:
    """Evaluate once per month bucket and once cumulatively, changing only the period."""
    snapshot = inputs.snapshot
    cutoff_date = cutoff.date()
    anchors = _anchors(snapshot)
    earliest = min(anchors) if anchors else cutoff_date

    monthly: list[KpiBundle] = []
    for bucket in _month_buckets(earliest, cutoff_date):
        month_last_day = _month_end(bucket)
        # SDD 002 rejects a period end beyond the cutoff. Evaluate the current
        # partial month to the cutoff, then persist the calendar-month end so
        # every MONTH row keeps the approved first/last-day grain.
        evaluation_end = min(month_last_day, cutoff_date)
        period = Period(
            start=bucket,
            end=evaluation_end,
            cutoff=cutoff,
        )
        bundle = evaluate(
            snapshot,
            period=period,
            sla_catalog=catalog,
            quality=inputs.quality_for(period.start, period.end),
        )
        if evaluation_end != month_last_day:
            bundle = replace(bundle, period_end=month_last_day)
        monthly.append(bundle)

    cumulative_period = Period(start=earliest, end=cutoff_date, cutoff=cutoff)
    cumulative = evaluate(
        snapshot,
        period=cumulative_period,
        sla_catalog=catalog,
        quality=inputs.quality_for(cumulative_period.start, cumulative_period.end),
    )
    return monthly, cumulative


def _anchors(snapshot: Any) -> list[date]:
    anchors: list[date] = []
    anchors.extend(
        row.requested_on for row in snapshot.requisitions if row.requested_on is not None
    )
    anchors.extend(row.quoted_on for row in snapshot.quotes if row.quoted_on is not None)
    anchors.extend(row.ordered_on for row in snapshot.purchase_orders if row.ordered_on is not None)
    anchors.extend(row.delivered_on for row in snapshot.deliveries if row.delivered_on is not None)
    return anchors


def _month_buckets(start: date, end: date) -> Sequence[date]:
    current = date(start.year, start.month, 1)
    final = date(end.year, end.month, 1)
    buckets: list[date] = []
    while current <= final:
        buckets.append(current)
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)
    return buckets


def _month_end(value: date) -> date:
    return date(value.year, value.month, calendar.monthrange(value.year, value.month)[1])


def _resolve_cutoff(payload: Any, read_database_clock: Callable[[], datetime]) -> datetime:
    raw = payload.get("data_cutoff_at") if isinstance(payload, dict) else None
    if raw is None:
        return read_database_clock()
    if not isinstance(raw, str):
        raise PermanentJobError("ANALYTICS_CUTOFF_INVALID")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise PermanentJobError("ANALYTICS_CUTOFF_INVALID") from exc
    if parsed.tzinfo is None:
        raise PermanentJobError("ANALYTICS_CUTOFF_INVALID")
    return parsed.astimezone(UTC)


def _finish_failed(
    store: PostgresAnalyticsStore,
    run_id: uuid.UUID | None,
    code: str,
    started: float,
) -> None:
    if run_id is None:
        return
    try:
        store.finish_run(
            run_id,
            status="FAILED",
            duration_ms=int((time.monotonic() - started) * 1000),
            error_code=code,
            error_message="Analytics refresh failed; the prior snapshot was retained.",
        )
    except Exception:  # pragma: no cover - never mask the original failure
        logger.exception("analytics_refresh_finish_failed", code=code)


__all__ = ["AnalyticsBudgetExceeded", "AnalyticsRefreshHandler"]
