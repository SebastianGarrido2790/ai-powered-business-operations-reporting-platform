"""Curated-snapshot adapter tests for SDD 002 Stage 2."""

from pathlib import Path

import pytest
from support.kpi_cases import inputs, quote, requisition, supplier

import app.modules.sourcing.kpi.inputs as inputs_module
from app.modules.sourcing.kpi.errors import KpiContractError


def test_snapshot_maps_known_columns() -> None:
    snapshot = inputs(
        suppliers=[supplier()],
        requisitions=[requisition()],
        quotes=[quote()],
    )
    assert snapshot.suppliers[0].origin_external_record_id == "SUP-1"
    assert snapshot.requisitions[0].requested_on is not None
    assert snapshot.quotes[0].lead_time_days == 10


def test_absent_optional_values_stay_none() -> None:
    snapshot = inputs(
        quotes=[quote(quoted_on=None, lead_time_days=None, amount=None, currency=None)]
    )
    row = snapshot.quotes[0]
    assert row.quoted_on is None
    assert row.lead_time_days is None
    assert row.amount is None
    assert row.currency is None


def test_bool_is_never_accepted_as_an_integer() -> None:
    with pytest.raises(KpiContractError) as error:
        inputs(quotes=[quote(lead_time_days=True)])
    assert error.value.code == "KPI_INVALID_INTEGER_TYPE"


def test_non_date_is_rejected() -> None:
    with pytest.raises(KpiContractError) as error:
        inputs(requisitions=[requisition(requested_on="2026-01-02")])
    assert error.value.code == "KPI_INVALID_DATE_TYPE"


def test_unknown_keys_are_ignored() -> None:
    snapshot = inputs(suppliers=[supplier(unknown_field="ignored")])
    assert snapshot.suppliers[0].id == "s1"


def test_collections_are_sorted_by_id() -> None:
    snapshot = inputs(suppliers=[supplier(id="b"), supplier(id="a")])
    assert [row.id for row in snapshot.suppliers] == ["a", "b"]


def test_adapter_source_has_no_orm_dependency() -> None:
    assert inputs_module.__file__ is not None
    text = Path(inputs_module.__file__).read_text(encoding="utf-8").lower()
    assert "sqlalchemy" not in text
    assert "session" not in text
