"""SDD 007 Phase 2 checks: oracle import-freedom and exact fractions (no DB)."""

from __future__ import annotations

import ast
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from support import m3_ground_truth as oracle

ORACLE_FILE = Path(__file__).resolve().parent / "support" / "m3_ground_truth.py"


def test_oracle_imports_no_production_kpi_or_analytics_code() -> None:
    tree = ast.parse(ORACLE_FILE.read_text(encoding="utf-8"))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    forbidden_prefixes = ("app.modules.sourcing.analytics", "app.modules.sourcing.kpi")
    assert not [name for name in imported if name.startswith(forbidden_prefixes)], imported
    assert not any(name.startswith("app.") for name in imported), imported


def test_every_expected_rate_reduces_exactly() -> None:
    checked = 0
    for period_key in oracle.MONTH_KEYS:
        for code, row in oracle.expected_global(period_key).items():
            value = row[0]
            if code in {"OTD_RATE", "SLA_COMPLIANCE_RATE"} and row[2]:
                numerator = Decimal(str(row[1]))
                denominator = Decimal(str(row[2]))
                expected = Fraction(numerator) / Fraction(denominator)
                assert oracle.reduced_fraction(numerator, denominator) == expected
                assert value == oracle.rate_value(numerator, denominator)
                checked += 1
    for row in oracle.PRICE_VARIANCE.values():
        value = row[0]
        numerator = Decimal(str(row[1]))
        denominator = Decimal(str(row[2]))
        if denominator:
            expected = Fraction(numerator) / Fraction(denominator)
            assert oracle.reduced_fraction(numerator, denominator) == expected
            assert value == oracle.rate_value(numerator, denominator)
            checked += 1
    assert checked > 0


def test_sla_expectation_from_active_empty_catalog() -> None:
    expectation = oracle.sla_expectation()
    assert expectation["status"] == "NOT_APPLICABLE"
    assert expectation["applicable_case_count"] == 0
    assert expectation["not_applicable_case_count"] == len(oracle.SUPPLIERS) * 3
    assert expectation["catalog_version"] == "1.0.0"


def test_zero_denominator_and_boundary_literals() -> None:
    may = oracle.expected_global("2026-05-01")
    assert may["OTD_RATE"][0] is None and may["OTD_RATE"][2] == Decimal(0)
    assert may["AVG_LEAD_TIME_DAYS"][0] is None
    # cancelled-only spend: DELTA has no March spend row, ALPHA no May spend row
    assert ("2026-03-01", oracle.DELTA, "EUR") not in oracle.PO_SPEND
    assert ("2026-05-01", oracle.ALPHA, "USD") not in oracle.PO_SPEND
    # exactly-one-quote variance exists: ALPHA Jan == 20/100
    jan = oracle.PRICE_VARIANCE[("2026-01-01", oracle.ALPHA, "USD")]
    assert jan[1] == Decimal("20.0000") and jan[2] == Decimal("100.0000")
