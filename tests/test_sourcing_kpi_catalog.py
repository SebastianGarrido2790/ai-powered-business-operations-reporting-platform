"""KPI catalog contract tests for SDD 002 Stage 2."""

import re

import pytest

from app.modules.sourcing.kpi.catalog import (
    KPI_BY_CODE,
    KPI_CATALOG_VERSION,
    KPI_DEFINITIONS,
    KpiCode,
    lookup,
    validate_code,
)
from app.modules.sourcing.kpi.errors import KpiContractError

_UNITS = {"rate", "days", "count", "money", "ratio"}
_GRAINS = {"global", "supplier", "supplier_currency"}


def test_catalog_is_closed_at_fourteen_unique_definitions() -> None:
    assert re.fullmatch(r"\d+\.\d+\.\d+", KPI_CATALOG_VERSION)
    assert KPI_CATALOG_VERSION == "1.0.0"
    assert len(KPI_DEFINITIONS) == 14
    codes = [definition.code for definition in KPI_DEFINITIONS]
    assert len(set(codes)) == 14
    assert set(KPI_BY_CODE) == set(KpiCode)


def test_every_definition_carries_owner_unit_grain_population_and_formula() -> None:
    for definition in KPI_DEFINITIONS:
        assert definition.owner.strip()
        assert definition.unit in _UNITS
        assert definition.grain in _GRAINS
        assert definition.population.strip()
        assert definition.formula.strip()


def test_composite_is_not_a_catalog_definition() -> None:
    codes = {definition.code.value for definition in KPI_DEFINITIONS}
    assert "DATA_QUALITY_ISSUE_SUMMARY" not in codes
    assert "DATA_QUALITY_ISSUE_SUMMARY" not in {code.value for code in KpiCode}


def test_lookup_and_validation_parity() -> None:
    for code in KpiCode:
        assert lookup(code).code is code
        validate_code(code)
    with pytest.raises(KpiContractError) as error:
        lookup("NOT_A_CODE")  # type: ignore[arg-type]
    assert error.value.code == "KPI_DEFINITION_NOT_FOUND"
