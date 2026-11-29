"""Composition, determinism, and cutoff tests for SDD 002 Stage 2."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from support.kpi_cases import (
    PERIOD,
    delivery,
    empty_catalog,
    find,
    inputs,
    purchase_order,
    quote,
    requisition,
    supplier,
)

from app.modules.sourcing.kpi import KpiInputsSnapshot, evaluate
from app.modules.sourcing.kpi.errors import KpiContractError
from app.modules.sourcing.kpi.types import Period


def _populated(reverse: bool = False) -> KpiInputsSnapshot:
    suppliers = [supplier(id="s1"), supplier(id="s2", origin_external_record_id="SUP-2")]
    requisitions = [requisition(id="r1"), requisition(id="r2", supplier_id="s2")]
    quotes = [quote(id="q1"), quote(id="q2", supplier_id="s2", requisition_id="r2")]
    purchase_orders = [
        purchase_order(id="p1", supplier_id="s1"),
        purchase_order(id="p2", supplier_id="s2"),
    ]
    deliveries = [
        delivery(id="d1", purchase_order_id="p1", delivered_on=date(2026, 1, 14)),
        delivery(id="d2", purchase_order_id="p2", delivered_on=date(2026, 1, 19)),
    ]
    if reverse:
        suppliers.reverse()
        requisitions.reverse()
        quotes.reverse()
        purchase_orders.reverse()
        deliveries.reverse()
    return inputs(
        suppliers=suppliers,
        requisitions=requisitions,
        quotes=quotes,
        purchase_orders=purchase_orders,
        deliveries=deliveries,
    )


def test_results_are_independent_of_input_order() -> None:
    forward = evaluate(_populated(), period=PERIOD, sla_catalog=empty_catalog())
    backward = evaluate(_populated(reverse=True), period=PERIOD, sla_catalog=empty_catalog())
    assert forward.results == backward.results
    assert forward.sla_evaluations == backward.sla_evaluations


def test_every_result_stamps_version_period_and_cutoff() -> None:
    bundle = evaluate(_populated(), period=PERIOD, sla_catalog=empty_catalog())
    assert bundle.catalog_version == "1.0.0"
    for result in bundle.results:
        assert result.kpi_catalog_version == "1.0.0"
        assert result.period_start == PERIOD.start
        assert result.period_end == PERIOD.end
        assert result.data_cutoff_at == PERIOD.cutoff


def test_period_end_after_cutoff_is_rejected() -> None:
    bad = Period(
        start=date(2026, 1, 1),
        end=date(2026, 2, 2),
        cutoff=datetime(2026, 2, 1, tzinfo=UTC),
    )
    with pytest.raises(KpiContractError) as error:
        evaluate(inputs(), period=bad, sla_catalog=empty_catalog())
    assert error.value.code == "KPI_CUTOFF_INCONSISTENT"


def test_reversed_period_is_rejected() -> None:
    bad = Period(
        start=date(2026, 2, 1),
        end=date(2026, 1, 1),
        cutoff=datetime(2026, 2, 1, tzinfo=UTC),
    )
    with pytest.raises(KpiContractError) as error:
        evaluate(inputs(), period=bad, sla_catalog=empty_catalog())
    assert error.value.code == "KPI_PERIOD_INVALID"


def test_empty_population_yields_null_rates_and_zero_counts() -> None:
    bundle = evaluate(inputs(), period=PERIOD, sla_catalog=empty_catalog())
    assert find(bundle, "OTD_RATE").value is None
    assert find(bundle, "AVG_LEAD_TIME_DAYS").value is None
    assert find(bundle, "AVG_DELIVERY_DELAY_DAYS").value is None
    assert find(bundle, "LATE_DELIVERY_COUNT").value == Decimal(0)
    assert find(bundle, "SLA_COMPLIANCE_RATE").value is None


def test_repeated_calls_are_identical() -> None:
    first = evaluate(_populated(), period=PERIOD, sla_catalog=empty_catalog())
    second = evaluate(_populated(), period=PERIOD, sla_catalog=empty_catalog())
    assert first == second


def test_package_has_no_session_clock_or_filesystem_dependency() -> None:
    package_root = (
        Path(__file__).resolve().parents[1] / "src" / "app" / "modules" / "sourcing" / "kpi"
    )
    sources = list(package_root.glob("*.py"))
    assert sources
    forbidden_tokens = (
        "sqlalchemy",
        "sessionmaker",
        "Session(",
        "datetime.now(",
        "datetime.utcnow(",
        "time.time(",
        "open(",
        "Path(",
        "os.environ",
        "requests.",
    )
    for source in sources:
        text = source.read_text(encoding="utf-8")
        for token in forbidden_tokens:
            assert token not in text, f"{source.name} must not reference {token!r}"
