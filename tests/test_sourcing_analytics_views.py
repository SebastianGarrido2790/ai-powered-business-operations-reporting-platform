"""PostgreSQL tests for the SDD 003 BI contract views and reader role."""

import os
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, text
from support import analytics_cases

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = [
    requires_database,
    pytest.mark.usefixtures("clean_analytics_tables"),
]

BI_ROLE = "bopf_bi_reader"

EXPECTED_COLUMNS: dict[str, tuple[str, ...]] = {
    "v_dim_suppliers": (
        "id",
        "refresh_run_id",
        "data_cutoff_at",
        "name",
        "country",
        "category",
        "origin_source_id",
        "origin_external_record_id",
        "sla_coverage",
        "validation_status",
        "reconciliation_status",
    ),
    "v_fact_requisitions": (
        "id",
        "refresh_run_id",
        "data_cutoff_at",
        "period_month",
        "requisition_number",
        "supplier_id",
        "requested_on",
        "needed_by",
        "status",
        "origin_source_id",
        "reconciliation_status",
        "validation_status",
    ),
    "v_fact_quotes": (
        "id",
        "refresh_run_id",
        "data_cutoff_at",
        "period_month",
        "quote_number",
        "supplier_id",
        "requisition_id",
        "quoted_on",
        "quoted_lead_time_days",
        "amount",
        "currency",
        "quote_response_days",
        "origin_source_id",
        "reconciliation_status",
        "validation_status",
    ),
    "v_fact_purchase_orders": (
        "id",
        "refresh_run_id",
        "data_cutoff_at",
        "period_month",
        "purchase_order_number",
        "supplier_id",
        "requisition_id",
        "ordered_on",
        "committed_delivery_date",
        "status",
        "total_amount",
        "currency",
        "is_pending",
        "is_overdue",
        "origin_source_id",
        "reconciliation_status",
        "validation_status",
    ),
    "v_fact_deliveries": (
        "id",
        "refresh_run_id",
        "data_cutoff_at",
        "period_month",
        "delivery_number",
        "purchase_order_id",
        "delivered_on",
        "is_on_time",
        "lead_time_days",
        "delay_days",
        "sla_status",
        "origin_source_id",
        "reconciliation_status",
        "validation_status",
    ),
    "v_operational_kpis": (
        "refresh_run_id",
        "data_cutoff_at",
        "period_kind",
        "period_start",
        "period_end",
        "kpi_code",
        "kpi_catalog_version",
        "supplier_id",
        "origin_source_id",
        "supplier_name",
        "country",
        "category",
        "currency",
        "value",
        "numerator",
        "denominator",
        "eligible_count",
        "excluded_unmeasurable_count",
        "unlinked_count",
        "warning_included_count",
        "evidence_entity_ids",
        "evidence_truncated",
    ),
    "v_supplier_performance": (
        "id",
        "refresh_run_id",
        "data_cutoff_at",
        "period_kind",
        "period_start",
        "period_end",
        "supplier_id",
        "origin_source_id",
        "supplier_name",
        "otd_rate",
        "average_lead_time_days",
        "average_delay_days",
        "average_quote_response_days",
        "spend_by_currency",
        "sla_applicable_case_count",
        "sla_compliant_case_count",
        "sla_breach_case_count",
        "sla_unmeasurable_case_count",
        "sla_not_applicable_case_count",
        "kpi_catalog_version",
        "sla_catalog_version",
        "sla_config_hash",
    ),
    "v_sla_compliance": (
        "id",
        "refresh_run_id",
        "data_cutoff_at",
        "period_kind",
        "period_start",
        "period_end",
        "supplier_id",
        "origin_source_id",
        "supplier_name",
        "metric",
        "sla_id",
        "rule_scope_type",
        "target",
        "effective_from",
        "effective_to",
        "sla_status",
        "case_value",
        "numerator",
        "denominator",
        "eligible_count",
        "unmeasurable_count",
        "not_applicable_count",
        "evidence_entity_ids",
        "evidence_truncated",
        "sla_catalog_version",
        "sla_config_hash",
    ),
    "v_operational_risks": (
        "id",
        "refresh_run_id",
        "data_cutoff_at",
        "period_kind",
        "period_start",
        "period_end",
        "late_delivery_count",
        "overdue_po_count",
        "sla_breach_count",
        "quarantined_source_record_count",
        "warning_curated_row_count",
        "unresolved_link_count",
        "ambiguous_link_count",
        "late_delivery_evidence",
        "overdue_po_evidence",
        "sla_breach_evidence",
        "quarantined_evidence",
        "warning_evidence",
        "unresolved_evidence",
        "ambiguous_evidence",
        "late_delivery_evidence_truncated",
        "overdue_po_evidence_truncated",
        "sla_breach_evidence_truncated",
        "quarantined_evidence_truncated",
        "warning_evidence_truncated",
        "unresolved_evidence_truncated",
        "ambiguous_evidence_truncated",
        "kpi_catalog_version",
        "sla_catalog_version",
        "sla_config_hash",
    ),
    "v_data_freshness": (
        "refresh_run_id",
        "job_id",
        "data_cutoff_at",
        "source_ingestion_watermark",
        "kpi_catalog_version",
        "sla_catalog_version",
        "sla_config_hash",
        "started_at",
        "completed_at",
        "duration_ms",
        "row_counts",
    ),
}


@pytest.fixture(autouse=True)
def clean_analytics_tables(sourcing_engine: Engine) -> None:
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE analytics_sourcing.report_narratives, "
                "analytics_sourcing.report_runs, "
                + ", ".join(
                    f"analytics_sourcing.{table}" for table in analytics_cases.ANALYTICS_TABLES
                )
            )
        )


def _query(engine: Engine, sql: str) -> list[tuple[Any, ...]]:
    with engine.connect() as connection:
        return [tuple(row) for row in connection.execute(text(sql)).all()]


def test_views_expose_exactly_the_contract_columns(sourcing_engine: Engine) -> None:
    for view, expected in EXPECTED_COLUMNS.items():
        rows = _query(
            sourcing_engine,
            "SELECT column_name FROM information_schema.columns "
            f"WHERE table_schema = 'analytics_sourcing' AND table_name = '{view}' "
            "ORDER BY ordinal_position",
        )
        assert tuple(row[0] for row in rows) == expected, view


def test_view_column_types_match_their_sources(sourcing_engine: Engine) -> None:
    def column_type(view: str, name: str) -> tuple[Any, ...]:
        return _query(
            sourcing_engine,
            "SELECT data_type, numeric_precision, numeric_scale, udt_name "
            "FROM information_schema.columns "
            f"WHERE table_schema = 'analytics_sourcing' AND table_name = '{view}' "
            f"AND column_name = '{name}'",
        )[0]

    assert column_type("v_dim_suppliers", "sla_coverage")[3] == "_text"
    assert column_type("v_fact_quotes", "amount")[:3] == ("numeric", 18, 4)
    assert column_type("v_fact_deliveries", "is_on_time")[0] == "boolean"
    assert column_type("v_operational_kpis", "evidence_entity_ids")[3] == "_uuid"
    assert column_type("v_data_freshness", "row_counts")[3] == "jsonb"


def test_views_read_the_snapshot_written_by_one_refresh(sourcing_engine: Engine) -> None:
    summary = analytics_cases.handler(sourcing_engine)(analytics_cases.claim(uuid.uuid4()))

    assert summary["status"] == "SUCCEEDED"
    for view in EXPECTED_COLUMNS:
        count = _query(sourcing_engine, f"SELECT count(*) FROM analytics_sourcing.{view}")
        assert count[0][0] >= 1, view

    dim = _query(
        sourcing_engine,
        "SELECT name, country, category, sla_coverage FROM analytics_sourcing.v_dim_suppliers",
    )
    assert dim == [("Acme", "ES", "IT", ["MAX_LEAD_TIME_DAYS", "OTD_RATE"])]

    delivery = _query(
        sourcing_engine,
        "SELECT is_on_time, lead_time_days, delay_days FROM analytics_sourcing.v_fact_deliveries",
    )
    assert delivery == [(True, 8, 0)]


def test_data_freshness_returns_only_the_latest_succeeded_run(
    sourcing_engine: Engine,
) -> None:
    analytics_cases.handler(sourcing_engine)(analytics_cases.claim(uuid.uuid4()))

    latest_run = uuid.uuid4()
    with sourcing_engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO analytics_sourcing.refresh_runs "
                "(refresh_run_id, job_id, status, data_cutoff_at, kpi_catalog_version, "
                "sla_catalog_version, sla_config_hash, started_at, completed_at) "
                "VALUES (:id, :job, 'SUCCEEDED', :cutoff, '1.0.0', '1.0.0+x', :hash, "
                ":started, :completed)"
            ),
            {
                "id": latest_run,
                "job": uuid.uuid4(),
                "cutoff": datetime(2099, 2, 1, tzinfo=UTC),
                "hash": "b" * 64,
                "started": datetime(2099, 2, 1, tzinfo=UTC),
                "completed": datetime(2099, 2, 2, tzinfo=UTC),
            },
        )

    freshness = _query(
        sourcing_engine,
        "SELECT refresh_run_id FROM analytics_sourcing.v_data_freshness",
    )
    assert freshness == [(latest_run,)]


def test_bi_role_can_select_every_view(sourcing_engine: Engine) -> None:
    analytics_cases.handler(sourcing_engine)(analytics_cases.claim(uuid.uuid4()))

    with sourcing_engine.begin() as connection:
        connection.execute(text(f"SET LOCAL ROLE {BI_ROLE}"))
        for view in EXPECTED_COLUMNS:
            rows = connection.execute(
                text(f"SELECT count(*) FROM analytics_sourcing.{view}")
            ).scalar_one()
            assert rows >= 1, view


def test_bi_role_cannot_read_or_write_base_tables(sourcing_engine: Engine) -> None:
    analytics_cases.handler(sourcing_engine)(analytics_cases.claim(uuid.uuid4()))

    for statement in (
        "SELECT count(*) FROM analytics_sourcing.dim_suppliers",
        "SELECT count(*) FROM analytics_sourcing.refresh_runs",
        "SELECT count(*) FROM sourcing.suppliers",
        "SELECT count(*) FROM platform.jobs",
    ):
        with pytest.raises(Exception) as denied:
            with sourcing_engine.begin() as connection:
                connection.execute(text(f"SET LOCAL ROLE {BI_ROLE}"))
                connection.execute(text(statement))
        assert "permission denied" in str(denied.value).lower(), statement


def test_bi_role_cannot_mutate_views_or_create_objects(sourcing_engine: Engine) -> None:
    analytics_cases.handler(sourcing_engine)(analytics_cases.claim(uuid.uuid4()))

    for statement in (
        "DELETE FROM analytics_sourcing.v_dim_suppliers",
        "UPDATE analytics_sourcing.v_dim_suppliers SET name = 'x'",
        "INSERT INTO analytics_sourcing.v_fact_requisitions (id) VALUES (gen_random_uuid())",
        "CREATE TABLE analytics_sourcing.rogue (id int)",
    ):
        with pytest.raises(Exception) as denied:
            with sourcing_engine.begin() as connection:
                connection.execute(text(f"SET LOCAL ROLE {BI_ROLE}"))
                connection.execute(text(statement))
        assert "permission denied" in str(denied.value).lower(), statement
