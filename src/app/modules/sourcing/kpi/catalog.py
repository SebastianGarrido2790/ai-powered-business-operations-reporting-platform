"""KPI catalog — closed, versioned, and import-asserted.

Governed by:
- M3-D03: closed versioned KPI catalog; deterministic code owns formulas.
- M3-D03.1: eligibility, warning inclusion, exclusion counts, event-grain OTD,
  multi-currency partitioning, source-qualified supplier grain.
- M2-D05: dates, decimals, ISO currencies; no conversion or guessing.
- INV-003: Sourcing owns its KPI logic.
- INV-010 / ADR-009: deterministic testable business rules.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final, Literal

from .errors import KpiContractError

KPI_CATALOG_VERSION = "1.0.0"


class KpiCode(StrEnum):
    """Closed KPI codes — adding or removing any code requires a new catalog version."""

    OTD_RATE = "OTD_RATE"
    AVG_LEAD_TIME_DAYS = "AVG_LEAD_TIME_DAYS"
    AVG_DELIVERY_DELAY_DAYS = "AVG_DELIVERY_DELAY_DAYS"
    LATE_DELIVERY_COUNT = "LATE_DELIVERY_COUNT"
    SLA_COMPLIANCE_RATE = "SLA_COMPLIANCE_RATE"
    SLA_BREACH_COUNT = "SLA_BREACH_COUNT"
    OPEN_REQUISITION_COUNT = "OPEN_REQUISITION_COUNT"
    OPEN_REQUISITION_UNKNOWN_COUNT = "OPEN_REQUISITION_UNKNOWN_COUNT"
    PENDING_PO_COUNT = "PENDING_PO_COUNT"
    PENDING_PO_UNKNOWN_COUNT = "PENDING_PO_UNKNOWN_COUNT"
    OVERDUE_PO_COUNT = "OVERDUE_PO_COUNT"
    AVG_QUOTE_RESPONSE_DAYS = "AVG_QUOTE_RESPONSE_DAYS"
    PO_SPEND_BY_CURRENCY = "PO_SPEND_BY_CURRENCY"
    QUOTE_TO_PO_PRICE_VARIANCE = "QUOTE_TO_PO_PRICE_VARIANCE"


@dataclass(frozen=True)
class KpiDefinition:
    code: KpiCode
    name: str
    owner: str
    unit: Literal["rate", "days", "count", "money", "ratio"]
    grain: Literal["global", "supplier", "supplier_currency"]
    population: str
    formula: str


KPI_DEFINITIONS: Final[tuple[KpiDefinition, ...]] = (
    KpiDefinition(
        code=KpiCode.OTD_RATE,
        name="On-Time Delivery Rate",
        owner="Head of Procurement / Sourcing",
        unit="rate",
        grain="global",
        population=(
            "Deliveries with confirmed PO link, non-null delivered_on and "
            "PO committed_delivery_date"
        ),
        formula=(
            "Count where delivered_on <= committed_delivery_date divided by eligible deliveries"
        ),
    ),
    KpiDefinition(
        code=KpiCode.AVG_LEAD_TIME_DAYS,
        name="Average Lead Time (days)",
        owner="Head of Procurement / Sourcing",
        unit="days",
        grain="global",
        population=(
            "Deliveries with confirmed PO link, non-null ordered_on and delivered_on, "
            "and delivered_on >= ordered_on"
        ),
        formula="Sum of (delivered_on - ordered_on) days divided by eligible deliveries",
    ),
    KpiDefinition(
        code=KpiCode.AVG_DELIVERY_DELAY_DAYS,
        name="Average Delivery Delay (days)",
        owner="Head of Procurement / Sourcing",
        unit="days",
        grain="global",
        population=(
            "Late deliveries: same population as OTD_RATE and delivered_on > "
            "committed_delivery_date"
        ),
        formula=("Sum of (delivered_on - committed_delivery_date) days divided by late deliveries"),
    ),
    KpiDefinition(
        code=KpiCode.LATE_DELIVERY_COUNT,
        name="Late Delivery Count",
        owner="Head of Procurement / Sourcing",
        unit="count",
        grain="global",
        population="Same population as OTD_RATE and late deliveries",
        formula="Late delivery count",
    ),
    KpiDefinition(
        code=KpiCode.SLA_COMPLIANCE_RATE,
        name="SLA Compliance Rate",
        owner="BI / Data Analyst",
        unit="rate",
        grain="global",
        population="SLA evaluation cases that are applicable and measurable",
        formula="COMPLIANT / (COMPLIANT + BREACH); NOT_APPLICABLE and UNMEASURABLE excluded",
    ),
    KpiDefinition(
        code=KpiCode.SLA_BREACH_COUNT,
        name="SLA Breach Count",
        owner="BI / Data Analyst",
        unit="count",
        grain="global",
        population="Same applicable measurable cases as SLA_COMPLIANCE_RATE",
        formula="BREACH cases",
    ),
    KpiDefinition(
        code=KpiCode.OPEN_REQUISITION_COUNT,
        name="Open Requisition Count",
        owner="Head of Procurement / Sourcing",
        unit="count",
        grain="global",
        population="Requisitions with status = 'OPEN'",
        formula="Count",
    ),
    KpiDefinition(
        code=KpiCode.OPEN_REQUISITION_UNKNOWN_COUNT,
        name="Open Requisition Unknown Count",
        owner="Head of Procurement / Sourcing",
        unit="count",
        grain="global",
        population="Requisitions with status IS NULL and no confirmed linked PO",
        formula="Count",
    ),
    KpiDefinition(
        code=KpiCode.PENDING_PO_COUNT,
        name="Pending PO Count",
        owner="Head of Procurement / Sourcing",
        unit="count",
        grain="global",
        population="POs with status IN ('OPEN', 'PARTIALLY_DELIVERED')",
        formula="Count",
    ),
    KpiDefinition(
        code=KpiCode.PENDING_PO_UNKNOWN_COUNT,
        name="Pending PO Unknown Count",
        owner="Head of Procurement / Sourcing",
        unit="count",
        grain="global",
        population="POs with status IS NULL and no confirmed linked delivery",
        formula="Count",
    ),
    KpiDefinition(
        code=KpiCode.OVERDUE_PO_COUNT,
        name="Overdue PO Count",
        owner="Head of Procurement / Sourcing",
        unit="count",
        grain="global",
        population=(
            "POs with status IN ('OPEN', 'PARTIALLY_DELIVERED') and "
            "committed_delivery_date < cutoff_date"
        ),
        formula="Count",
    ),
    KpiDefinition(
        code=KpiCode.AVG_QUOTE_RESPONSE_DAYS,
        name="Average Quote Response (days)",
        owner="Head of Procurement / Sourcing",
        unit="days",
        grain="supplier",
        population=(
            "Quotes with confirmed requisition link, non-null quoted_on and requisition "
            "requested_on, and quoted_on >= requested_on"
        ),
        formula="Sum of (quoted_on - requested_on) days divided by eligible quotes",
    ),
    KpiDefinition(
        code=KpiCode.PO_SPEND_BY_CURRENCY,
        name="PO Spend by Currency",
        owner="Head of Procurement / Sourcing",
        unit="money",
        grain="supplier_currency",
        population=(
            "POs with non-null total_amount and currency, and status IS DISTINCT FROM 'CANCELLED'"
        ),
        formula="Sum of total_amount grouped by (supplier, currency)",
    ),
    KpiDefinition(
        code=KpiCode.QUOTE_TO_PO_PRICE_VARIANCE,
        name="Quote-to-PO Price Variance",
        owner="Head of Procurement / Sourcing",
        unit="ratio",
        grain="supplier_currency",
        population=(
            "POs with confirmed requisition and supplier links, non-null amount/currency, "
            "status not CANCELLED, and exactly one quote linked to the same requisition, "
            "supplier, and currency with a non-null amount"
        ),
        formula="Sum of (PO.total_amount - quote.amount) divided by Sum of quote.amount",
    ),
)

_KPI_DEFINITION_COUNT = len(KPI_DEFINITIONS)
assert _KPI_DEFINITION_COUNT == 14, (
    f"KPI_DEFINITIONS must contain exactly 14 definitions; found {_KPI_DEFINITION_COUNT}."
)

KPI_BY_CODE: Final[Mapping[KpiCode, KpiDefinition]] = MappingProxyType(
    {defn.code: defn for defn in KPI_DEFINITIONS}
)


def lookup(code: KpiCode) -> KpiDefinition:
    """Return the definition for *code*, or raise KpiContractError."""
    try:
        return KPI_BY_CODE[code]
    except KeyError as exc:
        raise KpiContractError(
            code="KPI_DEFINITION_NOT_FOUND",
            message=f"Unknown KPI code {code!r}. Available codes: {list(KPI_BY_CODE)}",
        ) from exc


def validate_code(code: KpiCode) -> None:
    """Confirm a code belongs to the closed catalog; no-op if valid."""
    if code not in KPI_BY_CODE:
        raise KpiContractError(
            code="KPI_DEFINITION_NOT_FOUND",
            message=f"Unknown KPI code {code!r}. Available codes: {list(KPI_BY_CODE)}",
        )
