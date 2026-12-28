"""Pure grounding-verifier tests (SDD 004 FR-RN-05)."""

from __future__ import annotations

from app.modules.sourcing.reporting.narratives.fact_sheet import FactSheet
from app.modules.sourcing.reporting.narratives.schemas import (
    NarrativeClaim,
    NarrativeOutput,
    NarrativeSection,
)
from app.modules.sourcing.reporting.narratives.verifier import verify_narrative


def _sheet() -> FactSheet:
    return FactSheet(
        facts={
            "kpi_snapshot.otd_rate.value": "0.9234",
            "kpi_snapshot.orders.value": "1250",
            "report.period_end": "2026-09-30",
        },
        anomaly_context=None,
        anomaly_context_status="unavailable",
        fact_sheet_hash="sha256:test",
    )


def _output(text: str, refs: list[str]) -> NarrativeOutput:
    return NarrativeOutput(
        sections=[
            NarrativeSection(
                section="kpi_highlights",
                claims=[NarrativeClaim(text=text, fact_refs=refs)],
            )
        ]
    )


def test_matched_claim_passes() -> None:
    output = _output(
        "OTD was 0.9234 with 1250 orders in the period.",
        ["kpi_snapshot.otd_rate.value", "kpi_snapshot.orders.value"],
    )
    result = verify_narrative(output, _sheet())
    assert result["grounding_status"] == "PASSED"


def test_percentage_variant_passes() -> None:
    output = _output("OTD reached 92.34% this period.", ["kpi_snapshot.otd_rate.value"])
    result = verify_narrative(output, _sheet())
    assert result["grounding_status"] == "PASSED"


def test_altered_percentage_fails() -> None:
    output = _output("OTD reached 92.84% this period.", ["kpi_snapshot.otd_rate.value"])
    result = verify_narrative(output, _sheet())
    assert result["grounding_status"] == "FAILED"
    codes = {e["code"] for e in result["grounding_errors"]}  # type: ignore[attr-defined]
    assert "unsupported_number" in codes


def test_invented_number_fails() -> None:
    output = _output("There were 9999 orders.", ["kpi_snapshot.orders.value"])
    result = verify_narrative(output, _sheet())
    assert result["grounding_status"] == "FAILED"


def test_unknown_fact_key_fails() -> None:
    output = _output("Good performance overall.", ["kpi_snapshot.missing.value"])
    result = verify_narrative(output, _sheet())
    assert result["grounding_status"] == "FAILED"
    assert any(e["code"] == "unknown_fact_key" for e in result["grounding_errors"])  # type: ignore[attr-defined]


def test_unsupported_date_fails() -> None:
    output = _output("Period ended 2026-12-31.", ["report.period_end"])
    result = verify_narrative(output, _sheet())
    assert result["grounding_status"] == "FAILED"
