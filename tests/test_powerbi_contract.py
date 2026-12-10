"""Contract tests for the SDD 006 Power BI semantic model and report.

The committed artifacts (`contract.yaml`, TMDL, PBIR) are validated against the
live PostgreSQL catalog and against each other. Every test that needs the
database skips cleanly when ``BOPF_TEST_DATABASE_URL`` is unset; the manifest,
TMDL, PBIR, and drift checks still run.
"""

import json
import os
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from support import powerbi_contract as pbi

ROOT = Path(__file__).resolve().parents[1]
POWERBI = ROOT / "powerbi" / "sourcing"

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)

EXPECTED_VIEWS = {
    "v_dim_suppliers",
    "v_fact_requisitions",
    "v_fact_quotes",
    "v_fact_purchase_orders",
    "v_fact_deliveries",
    "v_operational_kpis",
    "v_supplier_performance",
    "v_sla_compliance",
    "v_operational_risks",
    "v_data_freshness",
}
EXPECTED_PAGES = {"Supplier Performance", "Operational Performance", "Management Overview"}


def _catalog_columns(engine: Engine) -> dict[str, dict[str, str]]:
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT table_name, column_name, data_type, udt_name "
                "FROM information_schema.columns "
                "WHERE table_schema = 'analytics_sourcing' "
                "ORDER BY table_name, ordinal_position"
            )
        ).all()
    catalog: dict[str, dict[str, str]] = {}
    for table, column, data_type, udt_name in rows:
        catalog.setdefault(str(table), {})[str(column)] = pbi.catalog_type(
            str(data_type), str(udt_name)
        )
    return catalog


def test_manifest_declares_the_ten_bi_views() -> None:
    contract = pbi.load_contract()
    assert contract.storage_mode == "import"
    assert contract.source_schema == "analytics_sourcing"
    assert contract.reader_role == "bopf_bi_reader"
    assert set(contract.views) == EXPECTED_VIEWS


def test_excluded_columns_carry_a_reason() -> None:
    contract = pbi.load_contract()
    for table in contract.tables:
        for column in table.excluded_columns:
            assert column.exclusion_reason in {"connector-unsupported", "not-needed"}
        for column in table.excluded_columns:
            if column.source_type in pbi.UNSUPPORTED_SOURCE_TYPES:
                assert column.exclusion_reason == "connector-unsupported", column.name


@requires_database
def test_every_view_exists_as_a_view(sourcing_engine: Engine) -> None:
    with sourcing_engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT table_name FROM information_schema.views "
                "WHERE table_schema = 'analytics_sourcing'"
            )
        ).all()
    assert EXPECTED_VIEWS <= {str(row[0]) for row in rows}


@requires_database
def test_declared_columns_match_database(sourcing_engine: Engine) -> None:
    contract = pbi.load_contract()
    catalog = _catalog_columns(sourcing_engine)
    problems = [
        problem
        for table in contract.tables
        for problem in pbi.column_drift(table, catalog.get(table.view, {}))
    ]
    assert problems == []


def test_tmdl_matches_the_manifest() -> None:
    contract = pbi.load_contract()
    model = pbi.load_model()
    assert pbi.tmdl_drift(contract, model) == []
    assert set(model.tables) == EXPECTED_VIEWS | {pbi.CALENDAR_TABLE}


def test_tmdl_uses_import_mode_only() -> None:
    for path in pbi.TABLES_DIR.glob("*.tmdl"):
        text_content = path.read_text(encoding="utf-8")
        assert "mode: import" in text_content, path.name
        assert "directQuery" not in text_content, path.name


def test_model_has_no_business_rule_calculations() -> None:
    """Only the Calendar date table may be calculated; no calculated columns exist."""
    for path in pbi.TABLES_DIR.glob("*.tmdl"):
        lines = path.read_text(encoding="utf-8").splitlines()
        for line in lines:
            if line.startswith("\tcolumn "):
                assert " = " not in line, f"{path.name}: calculated column {line.strip()}"
            if line.startswith("\tpartition ") and line.endswith("= calculated"):
                assert path.stem == pbi.CALENDAR_TABLE, f"{path.name}: calculated table"


def test_pbir_pages_and_fields_resolve() -> None:
    contract = pbi.load_contract()
    model = pbi.load_model()
    report = pbi.load_report()
    assert set(report.pages) == EXPECTED_PAGES
    assert pbi.report_drift(contract, model, report) == []


def test_every_page_shows_freshness() -> None:
    for page_json in pbi.PAGES_DIR.glob("*/page.json"):
        page_dir = page_json.parent
        references = [
            reference
            for visual_json in page_dir.glob("visuals/*/visual.json")
            for reference in pbi._walk_fields(  # noqa: SLF001 - test inspects page visuals
                json.loads(visual_json.read_text(encoding="utf-8"))
            )
        ]
        assert ("v_data_freshness", "Freshness Cutoff") in references, page_dir.name


def test_drift_missing_view_is_reported() -> None:
    contract = pbi.load_contract()
    model = pbi.load_model()
    pruned = contract.model_copy(
        update={"tables": [table for table in contract.tables if table.view != "v_fact_quotes"]}
    )
    problems = pbi.tmdl_drift(pruned, model)
    assert any("v_fact_quotes" in problem for problem in problems)


@requires_database
def test_drift_renamed_column_is_reported(sourcing_engine: Engine) -> None:
    contract = pbi.load_contract()
    catalog = _catalog_columns(sourcing_engine)
    table = contract.table("v_fact_quotes")
    renamed = [
        column.model_copy(update={"name": "amount_renamed"}) if column.name == "amount" else column
        for column in table.columns
    ]
    drifted = table.model_copy(update={"columns": renamed})
    problems = pbi.column_drift(drifted, catalog["v_fact_quotes"])
    assert any("amount" in problem for problem in problems)


@requires_database
def test_drift_retyped_column_is_reported(sourcing_engine: Engine) -> None:
    contract = pbi.load_contract()
    catalog = _catalog_columns(sourcing_engine)
    table = contract.table("v_fact_quotes")
    retyped = [
        column.model_copy(update={"source_type": "integer"}) if column.name == "amount" else column
        for column in table.columns
    ]
    drifted = table.model_copy(update={"columns": retyped})
    problems = pbi.column_drift(drifted, catalog["v_fact_quotes"])
    assert any("amount" in problem and "integer" in problem for problem in problems)


def test_drift_base_table_reference_is_reported() -> None:
    problems = pbi._reference_problems(  # noqa: SLF001 - drift helper under test
        "SELECT id FROM sourcing.suppliers"
    )
    assert problems
    problems = pbi._reference_problems(  # noqa: SLF001
        "SELECT id FROM platform.jobs"
    )
    assert problems


@requires_database
def test_bi_reader_can_select_every_view(sourcing_engine: Engine) -> None:
    contract = pbi.load_contract()
    with sourcing_engine.begin() as connection:
        connection.execute(text(f"SET LOCAL ROLE {contract.reader_role}"))
        for view in contract.views:
            connection.execute(text(f"SELECT count(*) FROM analytics_sourcing.{view}")).scalar_one()


@requires_database
def test_bi_reader_cannot_read_base_tables(sourcing_engine: Engine) -> None:
    contract = pbi.load_contract()
    for statement in (
        "SELECT count(*) FROM analytics_sourcing.dim_suppliers",
        "SELECT count(*) FROM sourcing.suppliers",
    ):
        with pytest.raises(Exception) as denied:
            with sourcing_engine.begin() as connection:
                connection.execute(text(f"SET LOCAL ROLE {contract.reader_role}"))
                connection.execute(text(statement))
        assert "permission denied" in str(denied.value).lower(), statement


def test_artifacts_are_present_and_no_binary_or_local_state() -> None:
    assert (POWERBI / "SourcingAnalytics.pbip").is_file()
    assert (POWERBI / "SourcingAnalytics.Report" / "definition.pbir").is_file()
    assert (POWERBI / "SourcingAnalytics.SemanticModel" / "definition.pbism").is_file()
    assert (POWERBI / "contract.yaml").is_file()
    assert (POWERBI / "README.md").is_file()
    assert len(list(pbi.TABLES_DIR.glob("*.tmdl"))) == len(EXPECTED_VIEWS) + 1
    assert len(list(pbi.PAGES_DIR.glob("*/page.json"))) == 3
    local_state = [
        path.name
        for path in POWERBI.rglob("*")
        if path.name in {".pbi", "localSettings.json"} or path.suffix in {".abf", ".pbix"}
    ]
    assert local_state == []


def test_gitignore_excludes_user_local_powerbi_state() -> None:
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (".pbi/", "*.abf", "*.pbix", "localSettings.json"):
        assert pattern in ignored, pattern
