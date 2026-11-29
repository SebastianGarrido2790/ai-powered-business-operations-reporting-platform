"""Operational risk summary tests for SDD 002 Stage 2."""

from dataclasses import FrozenInstanceError
from datetime import UTC, date, datetime

import pytest
from support.kpi_cases import (
    PERIOD,
    build_catalog,
    delivery,
    empty_catalog,
    inputs,
    purchase_order,
    quality,
    sla_rule,
    supplier,
)

from app.modules.sourcing.kpi import evaluate
from app.modules.sourcing.kpi.risk import assemble_risk_summary


def test_risk_summary_wires_seven_indicators_without_lifecycle_state() -> None:
    catalog = build_catalog(sla_rule(sla_id="OTD", metric="OTD_RATE", target="0.99"))
    bundle = evaluate(
        inputs(
            suppliers=[supplier()],
            purchase_orders=[purchase_order()],
            deliveries=[delivery(delivered_on=date(2026, 1, 19))],
        ),
        period=PERIOD,
        sla_catalog=catalog,
        quality=quality(
            quarantined={"source_record": 2},
            warning={"quote": 1},
            unresolved={"purchase_order": 3},
            ambiguous={"supplier": 1},
        ),
    )
    risk = bundle.risk_summary
    assert risk is not None
    assert risk.total_indicators == 7
    assert risk.late_delivery_count == 1
    assert risk.overdue_po_count == 1
    assert risk.sla_breach_count == 1
    assert risk.quarantined_source_record_count == 2
    assert risk.warning_curated_row_count == 1
    assert risk.unresolved_link_count == 3
    assert risk.ambiguous_link_count == 1
    for lifecycle_field in ("status", "assignee", "escalation", "acknowledged", "investigation"):
        assert not hasattr(risk, lifecycle_field)


def test_evidence_is_capped_and_flagged_at_one_hundred() -> None:
    summary = assemble_risk_summary(
        period_start=date(2026, 1, 1),
        period_end=date(2026, 1, 31),
        cutoff=datetime(2026, 1, 31, 23, 59, tzinfo=UTC),
        late_delivery_count=150,
        overdue_po_count=0,
        sla_breach_count=0,
        quarantined_source_record_count=0,
        warning_curated_row_count=0,
        unresolved_link_count=0,
        ambiguous_link_count=0,
        late_delivery_evidence=[f"d{index:03d}" for index in range(150)],
    )
    assert len(summary.late_delivery_evidence) == 100
    assert summary.late_delivery_evidence_truncated is True
    assert summary.late_delivery_evidence[0] == "d000"


def test_risk_summary_is_immutable() -> None:
    bundle = evaluate(inputs(), period=PERIOD, sla_catalog=empty_catalog())
    assert bundle.risk_summary is not None
    with pytest.raises(FrozenInstanceError):
        bundle.risk_summary.late_delivery_count = 5  # type: ignore[misc]
