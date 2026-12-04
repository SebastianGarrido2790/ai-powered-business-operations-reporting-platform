"""Bounded readers for the Sourcing analytics contract tables."""

from __future__ import annotations

import calendar
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any, cast

import sqlalchemy as sa
from sqlalchemy.engine import Engine, RowMapping

from .tables import (
    agg_operational_kpis,
    agg_operational_risks,
    agg_supplier_performance,
    refresh_runs,
)

_MAX_PAGE_SIZE = 100


class AnalyticsReadError(Exception):
    """Base class for analytics API read failures."""


class AnalyticsSnapshotUnavailable(AnalyticsReadError):
    """No stable successful analytics snapshot is available."""


@dataclass(frozen=True)
class AnalyticsPage:
    """A bounded result page with a total count."""

    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int


class AnalyticsReadStore:
    """Read one successful snapshot with bounded, deterministic pagination."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def list_kpis(
        self,
        *,
        period_kind: str,
        period_start: date | None,
        period_end: date | None,
        kpi_code: str | None,
        limit: int,
        offset: int,
    ) -> AnalyticsPage:
        _validate_page(limit, offset)
        if (period_start is None) != (period_end is None):
            raise ValueError("period_start and period_end must be supplied together.")
        if period_start is not None and period_end is not None and period_end < period_start:
            raise ValueError("period_end must not precede period_start.")
        if (
            period_kind == "MONTH"
            and period_start is not None
            and period_end is not None
            and (
                period_start.day != 1
                or period_end.day != calendar.monthrange(period_end.year, period_end.month)[1]
            )
        ):
            raise ValueError("MONTH KPI dates must align to whole calendar months.")

        with (
            self._engine.connect().execution_options(
                isolation_level="REPEATABLE READ"
            ) as connection,
            connection.begin(),
        ):
            refresh_id = _current_successful_refresh(connection)
            conditions: list[Any] = [
                agg_operational_kpis.c.refresh_run_id == refresh_id,
                agg_operational_kpis.c.period_kind == period_kind,
            ]
            if period_start is not None:
                conditions.extend(
                    (
                        agg_operational_kpis.c.period_start >= period_start,
                        agg_operational_kpis.c.period_end <= cast(date, period_end),
                    )
                )
            if kpi_code is not None:
                conditions.append(agg_operational_kpis.c.kpi_code == kpi_code)
            where = sa.and_(*conditions)
            total = int(
                connection.execute(
                    sa.select(sa.func.count()).select_from(agg_operational_kpis).where(where)
                ).scalar_one()
            )
            rows = connection.execute(
                sa.select(agg_operational_kpis)
                .where(where)
                .order_by(
                    agg_operational_kpis.c.period_start,
                    agg_operational_kpis.c.period_end,
                    agg_operational_kpis.c.kpi_code,
                    agg_operational_kpis.c.supplier_id,
                    agg_operational_kpis.c.currency,
                )
                .limit(limit)
                .offset(offset)
            ).mappings()
            return AnalyticsPage(
                items=[_json_row(row) for row in rows],
                total=total,
                limit=limit,
                offset=offset,
            )

    def list_supplier_performance(
        self,
        *,
        supplier_id: uuid.UUID | None,
        period_start: date | None,
        period_end: date | None,
        limit: int,
        offset: int,
    ) -> AnalyticsPage:
        _validate_page(limit, offset)
        if (period_start is None) != (period_end is None):
            raise ValueError("period_start and period_end must be supplied together.")
        if period_start is not None and period_end is not None and period_end < period_start:
            raise ValueError("period_end must not precede period_start.")
        if (
            period_start is not None
            and period_end is not None
            and (
                period_start.day != 1
                or period_end.day != calendar.monthrange(period_end.year, period_end.month)[1]
            )
        ):
            raise ValueError("supplier scorecard dates must align to whole calendar months.")

        with (
            self._engine.connect().execution_options(
                isolation_level="REPEATABLE READ"
            ) as connection,
            connection.begin(),
        ):
            refresh_id = _current_successful_refresh(connection)
            conditions: list[Any] = [
                agg_supplier_performance.c.refresh_run_id == refresh_id,
            ]
            if period_start is None:
                conditions.append(agg_supplier_performance.c.period_kind == "CUMULATIVE")
            else:
                conditions.extend(
                    (
                        agg_supplier_performance.c.period_kind == "MONTH",
                        agg_supplier_performance.c.period_start >= period_start,
                        agg_supplier_performance.c.period_end <= cast(date, period_end),
                    )
                )
            if supplier_id is not None:
                conditions.append(agg_supplier_performance.c.supplier_id == supplier_id)
            where = sa.and_(*conditions)
            total = int(
                connection.execute(
                    sa.select(sa.func.count()).select_from(agg_supplier_performance).where(where)
                ).scalar_one()
            )
            rows = connection.execute(
                sa.select(agg_supplier_performance)
                .where(where)
                .order_by(
                    agg_supplier_performance.c.period_start,
                    agg_supplier_performance.c.period_end,
                    agg_supplier_performance.c.supplier_id,
                )
                .limit(limit)
                .offset(offset)
            ).mappings()
            return AnalyticsPage(
                items=[_json_row(row) for row in rows],
                total=total,
                limit=limit,
                offset=offset,
            )

    def freshness(self) -> dict[str, Any] | None:
        statement = sa.text(
            "SELECT refresh_run_id, job_id, data_cutoff_at, source_ingestion_watermark, "
            "kpi_catalog_version, sla_catalog_version, sla_config_hash, started_at, "
            "completed_at, duration_ms, row_counts "
            "FROM analytics_sourcing.v_data_freshness"
        )
        with self._engine.connect() as connection:
            row = connection.execute(statement).mappings().first()
        return None if row is None else _json_row(row)


def _current_successful_refresh(connection: sa.Connection) -> uuid.UUID:
    active_run_id = connection.execute(
        sa.select(agg_operational_risks.c.refresh_run_id).limit(1)
    ).scalar_one_or_none()
    if active_run_id is None:
        raise AnalyticsSnapshotUnavailable("No analytics snapshot is available.")

    status = connection.execute(
        sa.select(refresh_runs.c.status).where(refresh_runs.c.refresh_run_id == active_run_id)
    ).scalar_one_or_none()
    if status != "SUCCEEDED":
        raise AnalyticsSnapshotUnavailable("The current analytics snapshot is not complete.")
    return cast(uuid.UUID, active_run_id)


def _validate_page(limit: int, offset: int) -> None:
    if limit < 1 or limit > _MAX_PAGE_SIZE:
        raise ValueError(f"limit must be between 1 and {_MAX_PAGE_SIZE}.")
    if offset < 0:
        raise ValueError("offset must be non-negative.")


def _json_row(row: RowMapping) -> dict[str, Any]:
    return dict(row)


__all__ = [
    "AnalyticsPage",
    "AnalyticsReadError",
    "AnalyticsReadStore",
    "AnalyticsSnapshotUnavailable",
]
