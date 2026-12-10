"""Contract parsing, validation, and drift checks for the SDD 006 Power BI artifacts.

The manifest (`powerbi/sourcing/contract.yaml`) is the single source of truth.
This module loads it, parses the derived TMDL semantic model and PBIR report, and
exposes pure comparison helpers. Tests assert that the derived artifacts agree
with the manifest and with the live PostgreSQL catalog, and that drift injected
into a copy of the manifest is reported instead of silently ignored.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Literal

import yaml  # type: ignore[import-untyped]
from pydantic import BaseModel, Field, model_validator

PROJECT_ROOT = Path(__file__).resolve().parents[2]
POWERBI_DIR = PROJECT_ROOT / "powerbi" / "sourcing"
CONTRACT_PATH = POWERBI_DIR / "contract.yaml"
PBI_PROJECT_PATH = POWERBI_DIR / "SourcingAnalytics.pbip"
SEMANTIC_MODEL_DIR = POWERBI_DIR / "SourcingAnalytics.SemanticModel" / "definition"
TABLES_DIR = SEMANTIC_MODEL_DIR / "tables"
REPORT_DIR = POWERBI_DIR / "SourcingAnalytics.Report" / "definition"
PAGES_DIR = REPORT_DIR / "pages"

ExclusionReason = Literal["connector-unsupported", "not-needed"]

# PostgreSQL source type (as reported by ``information_schema.columns``) mapped
# to the TMDL ``dataType`` the semantic model must use for exposed columns.
MODEL_TYPE_BY_SOURCE: dict[str, str] = {
    "uuid": "string",
    "varchar": "string",
    "timestamptz": "dateTime",
    "date": "dateTime",
    "integer": "int64",
    "numeric": "decimal",
    "boolean": "boolean",
}

CALENDAR_TABLE = "Calendar"
UNSUPPORTED_SOURCE_TYPES = {"uuid[]", "text[]", "jsonb"}


class ContractColumn(BaseModel):
    """One declared view column and its BI exposure decision."""

    name: str = Field(min_length=1)
    source_type: str = Field(min_length=1)
    model_type: str | None = None
    bi_exposed: bool
    exclusion_reason: ExclusionReason | None = None

    @model_validator(mode="after")
    def _check_exposure(self) -> ContractColumn:
        if self.bi_exposed:
            if self.model_type is None:
                raise ValueError(f"{self.name}: exposed column requires model_type")
            if self.exclusion_reason is not None:
                raise ValueError(f"{self.name}: exposed column must not have exclusion_reason")
            if self.source_type in UNSUPPORTED_SOURCE_TYPES:
                raise ValueError(f"{self.name}: {self.source_type} cannot be bi_exposed")
            expected = MODEL_TYPE_BY_SOURCE.get(self.source_type)
            if expected is not None and self.model_type != expected:
                raise ValueError(
                    f"{self.name}: {self.source_type} maps to {expected}, got {self.model_type}"
                )
        else:
            if self.model_type is not None:
                raise ValueError(f"{self.name}: excluded column must not declare model_type")
            if self.exclusion_reason is None:
                raise ValueError(f"{self.name}: excluded column requires exclusion_reason")
        return self


class ContractTable(BaseModel):
    """One ``analytics_sourcing.v_*`` view and its declared columns."""

    view: str = Field(pattern=r"^v_[a-z0-9_]+$")
    columns: list[ContractColumn] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_columns(self) -> ContractTable:
        names = [column.name for column in self.columns]
        if len(names) != len(set(names)):
            raise ValueError(f"{self.view}: duplicate column names")
        return self

    @property
    def exposed_columns(self) -> list[ContractColumn]:
        return [column for column in self.columns if column.bi_exposed]

    @property
    def excluded_columns(self) -> list[ContractColumn]:
        return [column for column in self.columns if not column.bi_exposed]


class BiContract(BaseModel):
    """Root of the BI contract manifest."""

    contract_version: str
    storage_mode: Literal["import"]
    source_schema: str
    reader_role: str
    tables: list[ContractTable] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_views(self) -> BiContract:
        views = [table.view for table in self.tables]
        if len(views) != len(set(views)):
            raise ValueError("duplicate view names in contract")
        return self

    @property
    def views(self) -> list[str]:
        return [table.view for table in self.tables]

    def table(self, view: str) -> ContractTable:
        for table in self.tables:
            if table.view == view:
                return table
        raise KeyError(view)


class TmdlColumn(BaseModel):
    """A parsed TMDL column definition."""

    name: str
    data_type: str


class TmdlTable(BaseModel):
    """A parsed TMDL table definition."""

    name: str
    columns: dict[str, TmdlColumn]
    measures: list[str]
    source_sql: str


class ParsedModel(BaseModel):
    """All tables parsed from the semantic-model definition."""

    tables: dict[str, TmdlTable]


class ParsedReport(BaseModel):
    """Page names and field references parsed from the PBIR report."""

    pages: list[str]
    references: list[tuple[str, str]]


def load_contract(path: Path = CONTRACT_PATH) -> BiContract:
    """Load and validate the contract manifest."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return BiContract.model_validate(raw)


_COLUMN_RE = re.compile(r"^\tcolumn (.+)$")
_DATATYPE_RE = re.compile(r"^\t\tdataType: (\S+)$")
_MEASURE_RE = re.compile(r"^\tmeasure ('([^']+)'|[^=\s]+) =")
_TABLE_RE = re.compile(r"^table (.+)$")
_SELECT_RE = re.compile(r'"(SELECT [^"]*)"')


def parse_tmdl_table(path: Path) -> TmdlTable:
    """Parse one table TMDL file into columns, measures, and partition SQL."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or not (match := _TABLE_RE.match(lines[0])):
        raise ValueError(f"{path.name}: missing table declaration")
    name = match.group(1).strip()

    columns: dict[str, TmdlColumn] = {}
    measures: list[str] = []
    current: str | None = None
    for line in lines[1:]:
        if column := _COLUMN_RE.match(line):
            current = column.group(1).strip()
            continue
        if measure := _MEASURE_RE.match(line):
            measures.append((measure.group(2) or measure.group(1)).strip())
            current = None
            continue
        if current is not None:
            if datatype := _DATATYPE_RE.match(line):
                columns[current] = TmdlColumn(name=current, data_type=datatype.group(1))
                current = None

    sources = _SELECT_RE.findall("\n".join(lines))
    if "= calculated" in "\n".join(lines):
        source_sql = ""
    elif len(sources) == 1:
        source_sql = sources[0]
    else:
        raise ValueError(f"{path.name}: expected exactly one partition SELECT, got {len(sources)}")
    return TmdlTable(name=name, columns=columns, measures=measures, source_sql=source_sql)


def load_model(tables_dir: Path = TABLES_DIR) -> ParsedModel:
    """Parse every committed table TMDL file."""
    parsed = {
        table.name: table
        for path in sorted(tables_dir.glob("*.tmdl"))
        if (table := parse_tmdl_table(path))
    }
    return ParsedModel(tables=parsed)


def _entity_of(expression: Any) -> str | None:
    if isinstance(expression, dict):
        source_ref = expression.get("SourceRef")
        if isinstance(source_ref, dict) and "Entity" in source_ref:
            return str(source_ref["Entity"])
    return None


def _walk_fields(node: Any) -> Iterable[tuple[str, str]]:
    if isinstance(node, dict):
        prop = node.get("Property")
        if isinstance(prop, str) and (entity := _entity_of(node.get("Expression"))) is not None:
            yield entity, prop
        for value in node.values():
            yield from _walk_fields(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk_fields(item)


def load_report(pages_dir: Path = PAGES_DIR) -> ParsedReport:
    """Parse page display names and every (entity, property) field reference."""
    pages: list[str] = []
    references: list[tuple[str, str]] = []
    for page_json in sorted(pages_dir.glob("*/page.json")):
        page = json.loads(page_json.read_text(encoding="utf-8"))
        pages.append(str(page["displayName"]))
        for visual_json in sorted(page_json.parent.glob("visuals/*/visual.json")):
            visual = json.loads(visual_json.read_text(encoding="utf-8"))
            references.extend(_walk_fields(visual))
    return ParsedReport(pages=pages, references=references)


def catalog_type(data_type: str, udt_name: str) -> str:
    """Normalize a PostgreSQL catalog type into the contract ``source_type`` vocabulary."""
    if data_type == "ARRAY":
        return {"_uuid": "uuid[]", "_text": "text[]"}.get(udt_name, udt_name)
    return {
        "int4": "integer",
        "bool": "boolean",
        "timestamptz": "timestamptz",
    }.get(udt_name, udt_name)


def column_drift(contract: ContractTable, actual: Mapping[str, str]) -> list[str]:
    """Return differences between the declared columns and the live catalog.

    ``actual`` maps column name to normalized source type. Any missing, extra, or
    retyped column is reported so drift fails loudly in both directions.
    """
    problems: list[str] = []
    declared = {column.name: column.source_type for column in contract.columns}
    for name, source_type in declared.items():
        if name not in actual:
            problems.append(f"{contract.view}.{name}: declared column missing from database")
        elif actual[name] != source_type:
            problems.append(
                f"{contract.view}.{name}: declared {source_type}, database has {actual[name]}"
            )
    for name in actual:
        if name not in declared:
            problems.append(f"{contract.view}.{name}: database column not declared in contract")
    return problems


def tmdl_drift(contract: BiContract, model: ParsedModel) -> list[str]:
    """Return differences between the manifest and the TMDL semantic model."""
    problems: list[str] = []
    expected_tables = set(contract.views) | {CALENDAR_TABLE}
    for name in expected_tables - set(model.tables):
        problems.append(f"{name}: table missing from TMDL")
    for name in set(model.tables) - expected_tables:
        problems.append(f"{name}: unexpected TMDL table")

    for table in contract.tables:
        parsed = model.tables.get(table.view)
        if parsed is None:
            continue
        expected = {column.name: column.model_type for column in table.exposed_columns}
        for name, model_type in expected.items():
            actual = parsed.columns.get(name)
            if actual is None:
                problems.append(f"{table.view}.{name}: exposed column missing from TMDL")
            elif model_type is not None and actual.data_type != model_type:
                problems.append(
                    f"{table.view}.{name}: expected {model_type}, TMDL has {actual.data_type}"
                )
        for name in parsed.columns:
            if name not in expected:
                problems.append(
                    f"{table.view}.{name}: TMDL imports a column not exposed in contract"
                )

        if table.view not in parsed.source_sql:
            problems.append(f"{table.view}: partition does not reference its view")
        problems.extend(_reference_problems(parsed.source_sql))
    return problems


def _reference_problems(source_sql: str) -> list[str]:
    problems = [
        f"forbidden reference in partition: {match}"
        for match in re.findall(r"(?<!analytics_)sourcing\.|platform\.", source_sql)
    ]
    for relation in re.findall(r"\bFROM\s+([A-Za-z0-9_.]+)", source_sql, flags=re.IGNORECASE):
        if not relation.startswith("analytics_sourcing.v_"):
            problems.append(f"partition reads non-view relation: {relation}")
    return problems


def report_drift(contract: BiContract, model: ParsedModel, report: ParsedReport) -> list[str]:
    """Return PBIR references that do not resolve to a declared table, column, or measure."""
    problems: list[str] = []
    allowed_columns: dict[str, set[str]] = {
        table.view: {column.name for column in table.exposed_columns} for table in contract.tables
    }
    allowed_measures: dict[str, set[str]] = {
        name: set(parsed.measures) for name, parsed in model.tables.items()
    }
    allowed_columns[CALENDAR_TABLE] = set(model.tables[CALENDAR_TABLE].columns)

    for entity, prop in report.references:
        if entity not in allowed_columns:
            problems.append(f"{entity}.{prop}: visual references an unknown table")
        elif prop not in allowed_columns[entity] and prop not in allowed_measures.get(
            entity, set()
        ):
            problems.append(f"{entity}.{prop}: visual references an undeclared field")
    return problems
