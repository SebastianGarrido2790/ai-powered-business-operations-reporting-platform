"""Independent ground-truth oracle for SDD 007 (hand-derived, no production imports).

Governed by:
- SDD 007 §3.3: expected values are explicit constants/small helpers derived by
  hand from the dataset inventory in ``tests/support/m3_dataset.py``. This module
  must never import ``app.modules.sourcing.analytics`` or any SDD 002 KPI code.
- Rates are stored as numerator/denominator plus the exact quantized ratio.

Derivation notes (dataset inventory, cutoff 2026-06-30):
- One delivery has no ``delivered_on`` (SYN-D-008A): it is anchor-missing and
  increments ``excluded_unmeasurable_count`` by 1 in every period, including
  CUMULATIVE, for all four delivery-family KPIs.
- One delivery is WARNING (quantity without unit, SYN-D-002, late by 2) and one
  quote is WARNING (currency without amount, SYN-Q-003): global warning counts
  are quote=1, delivery=1 in every period bundle.
- Unresolved curated rows: SYN-R-010 (supplier SYN-MISSING) and SYN-Q-014
  (requisition SYN-REQ-MISSING). The duplicate SYN-REQ-DUP inputs merge at
  promotion (identity cascade, latest requested_on 2026-02-04 wins), so
  SYN-Q-006 is CONFIRMED against the merged requisition and no AMBIGUOUS
  curated link materializes (ambiguous_link_count = 0).
- One supplier payload (SYN-BAD) quarantines; its ``received_at`` is the real
  ingestion time, outside every dataset period, so period-scoped quarantined
  counts are 0 in all periods including CUMULATIVE.
- CUMULATIVE period_start is the earliest anchor date in the data: 2026-01-02.
- SLA catalog (``config/sourcing/slas.yaml``) is empty, so every SLA case is
  NOT_APPLICABLE with a zero applicable denominator (see ``sla_expectation``).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path
from typing import Final

import yaml  # type: ignore[import-untyped]

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SLA_FILE = PROJECT_ROOT / "config" / "sourcing" / "slas.yaml"

CUTOFF_DATE: Final[date] = date(2026, 6, 30)
# (period_kind, period_start, period_end) in refresh order.
PERIODS: Final[tuple[tuple[str, date, date], ...]] = (
    ("MONTH", date(2026, 1, 1), date(2026, 1, 31)),
    ("MONTH", date(2026, 2, 1), date(2026, 2, 28)),
    ("MONTH", date(2026, 3, 1), date(2026, 3, 31)),
    ("MONTH", date(2026, 4, 1), date(2026, 4, 30)),
    ("MONTH", date(2026, 5, 1), date(2026, 5, 31)),
    ("MONTH", date(2026, 6, 1), date(2026, 6, 30)),
    ("CUMULATIVE", date(2026, 1, 2), date(2026, 6, 30)),
)
MONTH_KEYS: Final[tuple[str, ...]] = tuple(p[1].isoformat() for p in PERIODS)
CUMULATIVE_KEY: Final[str] = PERIODS[-1][1].isoformat()

# Supplier identity key used by the oracle: (origin_source_id, external id).
ALPHA = ("erp_master_data", "SYN-AAA")
BETA = ("erp_master_data", "SYN-BBB")
GAMMA = ("erp_master_data", "SYN-CCC")
DELTA = ("erp_master_data", "SYN-DDD")
PAIR_ERP = ("erp_master_data", "SYN-PAIR")
PAIR_FILE = ("supplier_file", "SYN-PAIR")
SUPPLIERS: Final[tuple[tuple[str, str], ...]] = (ALPHA, BETA, GAMMA, DELTA, PAIR_ERP, PAIR_FILE)

_RATES_Q = Decimal("0.000001")
_DAYS_Q = Decimal("0.01")
_MONEY_Q = Decimal("0.0001")


def rate_value(numerator: int | Decimal, denominator: int | Decimal) -> Decimal | None:
    """Exact ratio quantized to 6dp HALF_UP; None on zero denominator."""
    num, den = Decimal(numerator), Decimal(denominator)
    if den == 0:
        return None
    return (num / den).quantize(_RATES_Q, rounding=ROUND_HALF_UP)


def day_average(total: int | Decimal, count: int) -> Decimal | None:
    if count == 0:
        return None
    return (Decimal(total) / Decimal(count)).quantize(_DAYS_Q, rounding=ROUND_HALF_UP)


def money_value(total: Decimal) -> Decimal:
    return total.quantize(_MONEY_Q, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Global KPIs per period key (period_start ISO).
# Delivery tuple: (otd_num, otd_den, lead_total, lead_count, delay_total,
#                  late_count, warning_included_in_otd_lead_delay_late)
# The anchor-missing delivery adds excluded=1 in every period (see docstring).
# ---------------------------------------------------------------------------
DELIVERY: Final[Mapping[str, tuple[int, int, int, int, int, int, int]]] = {
    "2026-01-01": (1, 2, 13, 2, 2, 1, 1),
    "2026-02-01": (2, 2, 25, 2, 0, 0, 0),
    "2026-03-01": (0, 1, 9, 1, 2, 1, 0),
    "2026-04-01": (2, 2, 21, 2, 0, 0, 0),
    "2026-05-01": (0, 0, 0, 0, 0, 0, 0),  # zero-denominator period
    "2026-06-01": (1, 2, 24, 2, 5, 1, 0),
    "2026-01-02": (6, 9, 92, 9, 9, 3, 1),  # CUMULATIVE
}
DELIVERY_EXCLUDED: Final[int] = 1  # SYN-D-008A anchor-missing in every period

# Tracking tuple per period: (open_req, open_req_unknown, pending_po,
#                             pending_po_unknown, overdue_po). Excluded=0,
# unlinked=0, warning=0 for all tracking KPIs in this dataset.
TRACKING: Final[Mapping[str, tuple[int, int, int, int, int]]] = {
    "2026-01-01": (1, 1, 2, 0, 2),
    "2026-02-01": (1, 0, 1, 0, 1),
    "2026-03-01": (2, 0, 1, 0, 1),
    "2026-04-01": (1, 0, 1, 0, 1),
    "2026-05-01": (1, 0, 1, 0, 1),
    "2026-06-01": (1, 0, 1, 0, 0),  # SYN-PO-012 committed == cutoff: not overdue
    "2026-01-02": (7, 1, 7, 0, 6),
}

# Supplier-scoped rows: key (period_key, supplier_key, currency|None) ->
# (value, numerator, denominator, eligible, excluded, unlinked, warning).
# Values are Decimal|None. Only rows the engine emits are present.
QUOTE_RESPONSE: Final[Mapping[tuple[str, tuple[str, str], None], tuple[object, ...]]] = {
    ("2026-01-01", ALPHA, None): (Decimal("2.00"), 4, 2, 2, 0, 0, 1),
    ("2026-01-01", BETA, None): (Decimal("4.00"), 4, 1, 1, 0, 0, 0),
    ("2026-02-01", ALPHA, None): (Decimal("2.00"), 2, 1, 1, 0, 0, 0),
    # Ambiguous Q006 still resolves its requisition by number for quote
    # response (requested 2026-02-04 -> quoted 2026-02-07 = 3 days): eligible.
    ("2026-02-01", BETA, None): (Decimal("3.00"), 3, 1, 1, 0, 0, 0),
    ("2026-02-01", GAMMA, None): (Decimal("3.00"), 3, 1, 1, 0, 0, 0),
    ("2026-03-01", ALPHA, None): (Decimal("4.00"), 8, 2, 2, 0, 0, 0),
    ("2026-03-01", DELTA, None): (Decimal("2.00"), 2, 1, 1, 0, 0, 0),
    ("2026-04-01", BETA, None): (Decimal("1.00"), 1, 1, 1, 0, 0, 0),
    ("2026-04-01", PAIR_ERP, None): (Decimal("3.00"), 3, 1, 1, 0, 0, 0),
    ("2026-05-01", ALPHA, None): (Decimal("2.00"), 2, 1, 1, 0, 0, 0),
    ("2026-06-01", ALPHA, None): (None, 0, 0, 0, 0, 1, 0),  # unresolved Q014 unlinked
    ("2026-06-01", BETA, None): (Decimal("2.00"), 2, 1, 1, 0, 0, 0),
    ("2026-01-02", ALPHA, None): (Decimal("2.67"), 16, 6, 6, 0, 1, 1),
    ("2026-01-02", BETA, None): (Decimal("2.50"), 10, 4, 4, 0, 0, 0),
    ("2026-01-02", GAMMA, None): (Decimal("3.00"), 3, 1, 1, 0, 0, 0),
    ("2026-01-02", DELTA, None): (Decimal("2.00"), 2, 1, 1, 0, 0, 0),
    ("2026-01-02", PAIR_ERP, None): (Decimal("3.00"), 3, 1, 1, 0, 0, 0),
}

PO_SPEND: Final[Mapping[tuple[str, tuple[str, str], str], tuple[object, ...]]] = {
    ("2026-01-01", ALPHA, "USD"): (Decimal("170.0000"), Decimal("170.0000"), None, 2, 0, 0, 0),
    ("2026-01-01", BETA, "EUR"): (Decimal("200.0000"), Decimal("200.0000"), None, 1, 0, 0, 0),
    ("2026-02-01", ALPHA, "USD"): (Decimal("80.0000"), Decimal("80.0000"), None, 1, 0, 0, 0),
    ("2026-02-01", GAMMA, "EUR"): (Decimal("300.0000"), Decimal("300.0000"), None, 1, 0, 0, 0),
    ("2026-03-01", ALPHA, "USD"): (Decimal("66.0000"), Decimal("66.0000"), None, 1, 0, 0, 0),
    ("2026-04-01", BETA, "EUR"): (Decimal("150.0000"), Decimal("150.0000"), None, 1, 0, 0, 0),
    ("2026-04-01", PAIR_ERP, "EUR"): (Decimal("77.0000"), Decimal("77.0000"), None, 1, 0, 0, 0),
    ("2026-05-01", DELTA, "EUR"): (Decimal("999.0000"), Decimal("999.0000"), None, 1, 0, 0, 0),
    ("2026-06-01", ALPHA, "USD"): (Decimal("36.0000"), Decimal("36.0000"), None, 1, 0, 0, 0),
    ("2026-06-01", BETA, "EUR"): (Decimal("210.0000"), Decimal("210.0000"), None, 1, 0, 0, 0),
    ("2026-01-02", ALPHA, "USD"): (Decimal("352.0000"), Decimal("352.0000"), None, 5, 0, 0, 0),
    ("2026-01-02", BETA, "EUR"): (Decimal("560.0000"), Decimal("560.0000"), None, 3, 0, 0, 0),
    ("2026-01-02", GAMMA, "EUR"): (Decimal("300.0000"), Decimal("300.0000"), None, 1, 0, 0, 0),
    ("2026-01-02", DELTA, "EUR"): (Decimal("999.0000"), Decimal("999.0000"), None, 1, 0, 0, 0),
    ("2026-01-02", PAIR_ERP, "EUR"): (Decimal("77.0000"), Decimal("77.0000"), None, 1, 0, 0, 0),
}

# (value, numerator, denominator, eligible, excluded, unlinked, warning)
PRICE_VARIANCE: Final[Mapping[tuple[str, tuple[str, str], str], tuple[object, ...]]] = {
    ("2026-01-01", ALPHA, "USD"): (
        Decimal("0.200000"),
        Decimal("20.0000"),
        Decimal("100.0000"),
        1,
        1,
        0,
        0,
    ),
    ("2026-01-01", BETA, "EUR"): (None, Decimal("0.0000"), Decimal("0.0000"), 0, 0, 1, 0),
    ("2026-02-01", ALPHA, "USD"): (
        Decimal("0.000000"),
        Decimal("0.0000"),
        Decimal("80.0000"),
        1,
        0,
        0,
        0,
    ),
    ("2026-02-01", GAMMA, "EUR"): (
        Decimal("0.000000"),
        Decimal("0.0000"),
        Decimal("300.0000"),
        1,
        0,
        0,
        0,
    ),
    ("2026-03-01", ALPHA, "USD"): (
        Decimal("0.100000"),
        Decimal("6.0000"),
        Decimal("60.0000"),
        1,
        0,
        0,
        0,
    ),
    ("2026-04-01", BETA, "EUR"): (
        Decimal("0.000000"),
        Decimal("0.0000"),
        Decimal("150.0000"),
        1,
        0,
        0,
        0,
    ),
    ("2026-04-01", PAIR_ERP, "EUR"): (
        Decimal("0.100000"),
        Decimal("7.0000"),
        Decimal("70.0000"),
        1,
        0,
        0,
        0,
    ),
    ("2026-05-01", DELTA, "EUR"): (None, Decimal("0.0000"), Decimal("0.0000"), 0, 1, 0, 0),
    ("2026-06-01", ALPHA, "USD"): (None, Decimal("0.0000"), Decimal("0.0000"), 0, 1, 0, 0),
    ("2026-06-01", BETA, "EUR"): (
        Decimal("0.000000"),
        Decimal("0.0000"),
        Decimal("210.0000"),
        1,
        0,
        0,
        0,
    ),
    ("2026-01-02", ALPHA, "USD"): (
        Decimal("0.108333"),
        Decimal("26.0000"),
        Decimal("240.0000"),
        3,
        2,
        0,
        0,
    ),
    ("2026-01-02", BETA, "EUR"): (
        Decimal("0.000000"),
        Decimal("0.0000"),
        Decimal("360.0000"),
        2,
        0,
        1,
        0,
    ),
    ("2026-01-02", GAMMA, "EUR"): (
        Decimal("0.000000"),
        Decimal("0.0000"),
        Decimal("300.0000"),
        1,
        0,
        0,
        0,
    ),
    ("2026-01-02", DELTA, "EUR"): (None, Decimal("0.0000"), Decimal("0.0000"), 0, 1, 0, 0),
    ("2026-01-02", PAIR_ERP, "EUR"): (
        Decimal("0.100000"),
        Decimal("7.0000"),
        Decimal("70.0000"),
        1,
        0,
        0,
        0,
    ),
}

# Supplier performance per (period_key, supplier_key):
# (otd_rate_4dp|None, avg_lead_4dp|None, avg_delay_4dp|None,
#  avg_quote_response|None, spend_by_currency)
# Absent keys mean all-None/empty for that supplier-period.
PERFORMANCE: Final[Mapping[tuple[str, tuple[str, str]], tuple[object, ...]]] = {
    ("2026-01-01", ALPHA): (
        Decimal("0.5000"),
        Decimal("6.5000"),
        Decimal("2.0000"),
        Decimal("2.00"),
        {"USD": "170.0000"},
    ),
    ("2026-01-01", BETA): (None, None, None, Decimal("4.00"), {"EUR": "200.0000"}),
    ("2026-02-01", ALPHA): (
        Decimal("1.0000"),
        Decimal("11.0000"),
        None,
        Decimal("2.00"),
        {"USD": "80.0000"},
    ),
    ("2026-02-01", BETA): (None, None, None, Decimal("3.00"), {}),
    ("2026-02-01", GAMMA): (
        Decimal("1.0000"),
        Decimal("14.0000"),
        None,
        Decimal("3.00"),
        {"EUR": "300.0000"},
    ),
    ("2026-03-01", ALPHA): (
        Decimal("0.0000"),
        Decimal("9.0000"),
        Decimal("2.0000"),
        Decimal("4.00"),
        {"USD": "66.0000"},
    ),
    ("2026-03-01", DELTA): (None, None, None, Decimal("2.00"), {}),
    ("2026-04-01", BETA): (
        Decimal("1.0000"),
        Decimal("11.0000"),
        None,
        Decimal("1.00"),
        {"EUR": "150.0000"},
    ),
    ("2026-04-01", PAIR_ERP): (
        Decimal("1.0000"),
        Decimal("10.0000"),
        None,
        Decimal("3.00"),
        {"EUR": "77.0000"},
    ),
    ("2026-05-01", ALPHA): (None, None, None, Decimal("2.00"), {}),
    ("2026-05-01", DELTA): (None, None, None, None, {"EUR": "999.0000"}),
    ("2026-06-01", ALPHA): (
        Decimal("0.0000"),
        Decimal("19.0000"),
        Decimal("5.0000"),
        None,
        {"USD": "36.0000"},
    ),
    ("2026-06-01", BETA): (
        Decimal("1.0000"),
        Decimal("5.0000"),
        None,
        Decimal("2.00"),
        {"EUR": "210.0000"},
    ),
    ("2026-01-02", ALPHA): (
        Decimal("0.4000"),
        Decimal("10.4000"),
        Decimal("3.0000"),
        Decimal("2.67"),
        {"USD": "352.0000"},
    ),
    ("2026-01-02", BETA): (
        Decimal("1.0000"),
        Decimal("8.0000"),
        None,
        Decimal("2.50"),
        {"EUR": "560.0000"},
    ),
    ("2026-01-02", GAMMA): (
        Decimal("1.0000"),
        Decimal("14.0000"),
        None,
        Decimal("3.00"),
        {"EUR": "300.0000"},
    ),
    ("2026-01-02", DELTA): (None, None, None, Decimal("2.00"), {"EUR": "999.0000"}),
    ("2026-01-02", PAIR_ERP): (
        Decimal("1.0000"),
        Decimal("10.0000"),
        None,
        Decimal("3.00"),
        {"EUR": "77.0000"},
    ),
}

# Seven operational risk indicators (single CUMULATIVE row).
RISKS: Final[Mapping[str, int]] = {
    "late_delivery_count": 3,
    "overdue_po_count": 6,
    "sla_breach_count": 0,
    "quarantined_source_record_count": 0,
    "warning_curated_row_count": 2,
    "unresolved_link_count": 2,
    # Duplicate requisition_number inputs merge at promotion (identity
    # cascade), so no AMBIGUOUS curated link materializes; see dataset note.
    "ambiguous_link_count": 0,
}

# Data-quality component counts in report bundles: warning and unresolved
# are global in every bundle; quarantined is period-scoped by received_at
# (0 here, see module docstring); ambiguous is empty because the duplicate
# requisition_number inputs merge during promotion (identity cascade).
QUALITY: Final[Mapping[str, Mapping[str, int]]] = {
    "quarantined_by_entity": {},
    "warning_by_entity": {"quote": 1, "delivery": 1},
    "unresolved_by_entity": {"requisition": 1, "quote": 1},
    "ambiguous_by_entity": {},
}

SLA_METRICS: Final[tuple[str, ...]] = ("OTD_RATE", "MAX_LEAD_TIME_DAYS", "MAX_QUOTE_RESPONSE_DAYS")


def sla_expectation() -> dict[str, object]:
    """Expected SLA outcome from the active ``slas.yaml`` content.

    The shipped catalog is empty, so every (supplier, metric, period) case is
    NOT_APPLICABLE with zero applicable cases. A non-empty catalog requires a
    fresh hand derivation; fail loudly instead of guessing.
    """
    document = yaml.safe_load(SLA_FILE.read_text(encoding="utf-8")) or {}
    rules = document.get("rules") or []
    if rules:
        raise ValueError(
            "slas.yaml is no longer empty; SDD 007 SLA oracle must be re-derived by hand."
        )
    return {
        "status": "NOT_APPLICABLE",
        "applicable_case_count": 0,
        "compliant_case_count": 0,
        "breach_case_count": 0,
        "unmeasurable_case_count": 0,
        "not_applicable_case_count": len(SUPPLIERS) * len(SLA_METRICS),
        "catalog_version": str(document.get("catalog_version", "1.0.0")),
        "per_supplier_not_applicable": len(SLA_METRICS),
    }


def expected_global(period_key: str) -> dict[str, tuple[object, ...]]:
    """Global KPI tuples (value, numerator, denominator, eligible, excluded,
    unlinked, warning) for one period key, derived from the literal tables."""
    otd_num, otd_den, lead_total, lead_count, delay_total, late_count, warning = DELIVERY[
        period_key
    ]
    tracking = TRACKING[period_key]
    ex = DELIVERY_EXCLUDED
    return {
        "OTD_RATE": (
            rate_value(otd_num, otd_den),
            Decimal(otd_num),
            Decimal(otd_den),
            otd_den,
            ex,
            0,
            warning,
        ),
        "AVG_LEAD_TIME_DAYS": (
            day_average(lead_total, lead_count),
            Decimal(lead_total),
            Decimal(lead_count),
            lead_count,
            ex,
            0,
            warning,
        ),
        "AVG_DELIVERY_DELAY_DAYS": (
            day_average(delay_total, late_count),
            Decimal(delay_total),
            Decimal(late_count),
            late_count,
            ex,
            0,
            warning,
        ),
        "LATE_DELIVERY_COUNT": (
            Decimal(late_count),
            Decimal(late_count),
            None,
            late_count,
            ex,
            0,
            warning,
        ),
        "SLA_COMPLIANCE_RATE": (None, Decimal(0), Decimal(0), 0, 0, 0, 0),
        "SLA_BREACH_COUNT": (Decimal(0), Decimal(0), None, 0, 0, 0, 0),
        "OPEN_REQUISITION_COUNT": (
            Decimal(tracking[0]),
            Decimal(tracking[0]),
            None,
            tracking[0],
            0,
            0,
            0,
        ),
        "OPEN_REQUISITION_UNKNOWN_COUNT": (
            Decimal(tracking[1]),
            Decimal(tracking[1]),
            None,
            tracking[1],
            0,
            0,
            0,
        ),
        "PENDING_PO_COUNT": (
            Decimal(tracking[2]),
            Decimal(tracking[2]),
            None,
            tracking[2],
            0,
            0,
            0,
        ),
        "PENDING_PO_UNKNOWN_COUNT": (
            Decimal(tracking[3]),
            Decimal(tracking[3]),
            None,
            tracking[3],
            0,
            0,
            0,
        ),
        "OVERDUE_PO_COUNT": (
            Decimal(tracking[4]),
            Decimal(tracking[4]),
            None,
            tracking[4],
            0,
            0,
            0,
        ),
    }


def reduced_fraction(numerator: Decimal | int, denominator: Decimal | int) -> Fraction:
    """Exact reduced fraction for a rate assertion (zero denominator excluded
    by callers)."""
    return Fraction(Decimal(numerator)).limit_denominator(10**9) / Fraction(
        Decimal(denominator)
    ).limit_denominator(10**9)


def cutoff_datetime() -> datetime:
    return datetime(2026, 6, 30, 23, 59, tzinfo=None)  # tz added by caller comparison


__all__ = [
    "ALPHA",
    "BETA",
    "CUTOFF_DATE",
    "CUMULATIVE_KEY",
    "DELTA",
    "DELIVERY",
    "GAMMA",
    "MONTH_KEYS",
    "PAIR_ERP",
    "PAIR_FILE",
    "PERFORMANCE",
    "PERIODS",
    "PO_SPEND",
    "PRICE_VARIANCE",
    "QUALITY",
    "QUOTE_RESPONSE",
    "RISKS",
    "SLA_METRICS",
    "SUPPLIERS",
    "TRACKING",
    "day_average",
    "expected_global",
    "money_value",
    "rate_value",
    "reduced_fraction",
    "sla_expectation",
]
