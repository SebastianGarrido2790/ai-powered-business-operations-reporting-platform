"""Deterministic six-month synthetic dataset for SDD 007 integrated acceptance.

Governed by:
- SDD 007 §3.1/§3.2: fixed literals only (no ``random``, no wall-clock), ``SYN-``
  supplier codes, ``data_origin="synthetic"`` on every record, one fixed
  ``DATA_CUTOFF_AT``, six consecutive months, USD and EUR.
- NFR-DAT-05: every record is visibly synthetic; no real supplier identities.

Records are emitted as real connector inputs: ERP-stub payloads (reusing the
``tests/support/erp_stub.py`` token/routes), a supplier CSV for ``supplier_file``,
and an XLSX workbook for quotes. The E2E suite ingests the ERP and CSV streams
through the real submission/worker boundaries; the XLSX emitter is proven by a
round-trip parse test in ``tests/test_m3_dataset.py``.

Fixed cutoff: 2026-06-30T23:59:00Z. Periods: Jan-Jun 2026 (MONTH) + CUMULATIVE.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from io import BytesIO, StringIO
from typing import Any, Final

import httpx
import openpyxl  # type: ignore[import-untyped]

from support.erp_stub import ENTITY_ROUTES, STUB_BASE_PATH, STUB_TOKEN

DATA_CUTOFF_AT: Final[datetime] = datetime(2026, 6, 30, 23, 59, tzinfo=UTC)
PERIOD_MONTHS: Final[tuple[str, ...]] = (
    "2026-01",
    "2026-02",
    "2026-03",
    "2026-04",
    "2026-05",
    "2026-06",
)

_TS = "T09:00:00Z"


def _sup(ext: str, name: str, country: str, category: str, day: str) -> dict[str, Any]:
    return {
        "id": ext,
        "name": name,
        "country": country,
        "category": category,
        "updated_at": f"2026-01-{day}{_TS}",
        "data_origin": "synthetic",
    }


# ERP suppliers. SYN-BAD lacks ``name`` (required) and quarantines on ingestion.
SUPPLIERS_ERP: Final[tuple[dict[str, Any], ...]] = (
    _sup("SYN-AAA", "Synthetic Alpha", "USA", "COMPONENTS", "05"),
    _sup("SYN-BBB", "Synthetic Beta", "DEU", "SERVICES", "06"),
    _sup("SYN-CCC", "Synthetic Gamma", "GBR", "COMPONENTS", "07"),
    _sup("SYN-DDD", "Synthetic Delta", "FRA", "LOGISTICS", "08"),
    _sup("SYN-PAIR", "Synthetic Pair ERP", "NLD", "COMPONENTS", "09"),
    {"id": "SYN-BAD", "updated_at": "2026-01-10T09:00:00Z", "data_origin": "synthetic"},
)

# supplier_file CSV stream: same external id SYN-PAIR from a second source
# (the S6-F5/S6-F6 source-qualified identity pair). Only declared columns.
SUPPLIERS_CSV_ROWS: Final[tuple[dict[str, Any], ...]] = (
    {
        "supplier_code": "SYN-PAIR",
        "name": "Synthetic Pair File",
        "created_at": "2026-01-11T09:00:00Z",
        "data_origin": "synthetic",
    },
)


def _req(
    ext: str, number: str, supplier: str, requested: str, status: str | None
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": ext,
        "requisition_no": number,
        "supplier_code": supplier,
        "requested_on": requested,
        "updated_at": f"{requested}{_TS}",
        "data_origin": "synthetic",
    }
    if status is not None:
        row["status"] = status
    return row


REQUISITIONS: Final[tuple[dict[str, Any], ...]] = (
    _req("SYN-R-001", "SYN-REQ-001", "SYN-AAA", "2026-01-02", "CLOSED"),
    _req("SYN-R-002", "SYN-REQ-002", "SYN-AAA", "2026-01-03", "OPEN"),
    _req("SYN-R-003", "SYN-REQ-003", "SYN-BBB", "2026-01-08", None),  # unknown status, no PO
    _req("SYN-R-004", "SYN-REQ-004", "SYN-CCC", "2026-02-02", "CLOSED"),
    _req("SYN-R-005", "SYN-REQ-005", "SYN-AAA", "2026-02-10", "OPEN"),
    _req("SYN-R-DUP1", "SYN-REQ-DUP", "SYN-BBB", "2026-02-03", "CLOSED"),
    _req("SYN-R-DUP2", "SYN-REQ-DUP", "SYN-BBB", "2026-02-04", "CLOSED"),
    _req("SYN-R-008", "SYN-REQ-008", "SYN-DDD", "2026-03-02", "CLOSED"),
    _req("SYN-R-009", "SYN-REQ-009", "SYN-AAA", "2026-03-03", "OPEN"),
    _req("SYN-R-010", "SYN-REQ-010", "SYN-MISSING", "2026-03-05", "OPEN"),  # unresolved supplier
    _req("SYN-R-011", "SYN-REQ-011", "SYN-BBB", "2026-04-02", "CLOSED"),
    _req("SYN-R-012", "SYN-REQ-012", "SYN-PAIR", "2026-04-05", "OPEN"),
    _req("SYN-R-013", "SYN-REQ-013", "SYN-DDD", "2026-05-04", "OPEN"),
    _req("SYN-R-014", "SYN-REQ-014", "SYN-AAA", "2026-05-06", "CLOSED"),
    _req("SYN-R-015", "SYN-REQ-015", "SYN-BBB", "2026-06-02", "OPEN"),
    _req("SYN-R-016", "SYN-REQ-016", "SYN-AAA", "2026-06-03", "CLOSED"),
)


def _quo(
    ext: str,
    req: str,
    supplier: str,
    quoted: str,
    amount: str | None,
    currency: str | None,
    lead: int | None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": ext,
        "requisition_no": req,
        "supplier_code": supplier,
        "quoted_on": quoted,
        "updated_at": f"{quoted}{_TS}",
        "data_origin": "synthetic",
    }
    if amount is not None:
        row["amount"] = amount
    if currency is not None:
        row["currency"] = currency
    if lead is not None:
        row["lead_time_days"] = lead
    return row


QUOTES: Final[tuple[dict[str, Any], ...]] = (
    _quo("SYN-Q-001", "SYN-REQ-001", "SYN-AAA", "2026-01-05", "100.0000", "USD", 10),
    _quo("SYN-Q-002", "SYN-REQ-001", "SYN-BBB", "2026-01-06", "110.0000", "USD", 5),
    # currency present, amount absent (WARNING) and lead time absent
    _quo("SYN-Q-003", "SYN-REQ-002", "SYN-AAA", "2026-01-04", None, "USD", None),
    _quo("SYN-Q-004", "SYN-REQ-004", "SYN-CCC", "2026-02-05", "300.0000", "EUR", 7),
    _quo("SYN-Q-005", "SYN-REQ-005", "SYN-AAA", "2026-02-12", "80.0000", "USD", None),
    _quo(
        "SYN-Q-006", "SYN-REQ-DUP", "SYN-BBB", "2026-02-07", "90.0000", "EUR", 3
    ),  # refs merged dup req
    _quo("SYN-Q-007", "SYN-REQ-008", "SYN-DDD", "2026-03-04", "500.0000", "EUR", 12),
    _quo("SYN-Q-008", "SYN-REQ-009", "SYN-AAA", "2026-03-10", "60.0000", "USD", 4),
    _quo("SYN-Q-009", "SYN-REQ-010", "SYN-AAA", "2026-03-06", "40.0000", "USD", 2),
    _quo("SYN-Q-010", "SYN-REQ-011", "SYN-BBB", "2026-04-03", "150.0000", "EUR", 6),
    _quo("SYN-Q-011", "SYN-REQ-012", "SYN-PAIR", "2026-04-08", "70.0000", "EUR", None),
    _quo("SYN-Q-012", "SYN-REQ-014", "SYN-AAA", "2026-05-08", "45.0000", "USD", 9),
    _quo("SYN-Q-013", "SYN-REQ-015", "SYN-BBB", "2026-06-04", "210.0000", "EUR", 8),
    _quo(
        "SYN-Q-014", "SYN-REQ-MISSING", "SYN-AAA", "2026-06-05", "30.0000", "USD", 1
    ),  # unresolved req
)


def _po(
    ext: str,
    number: str,
    supplier: str,
    req: str | None,
    ordered: str,
    committed: str,
    status: str,
    amount: str,
    currency: str,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": ext,
        "po_number": number,
        "supplier_code": supplier,
        "amount": amount,
        "currency": currency,
        "ordered_on": ordered,
        "committed_delivery_date": committed,
        "status": status,
        "updated_at": f"{ordered}{_TS}",
        "data_origin": "synthetic",
    }
    if req is not None:
        row["requisition_no"] = req
    return row


PURCHASE_ORDERS: Final[tuple[dict[str, Any], ...]] = (
    _po(
        "SYN-P-001",
        "SYN-PO-001",
        "SYN-AAA",
        "SYN-REQ-001",
        "2026-01-06",
        "2026-01-15",
        "DELIVERED",
        "120.0000",
        "USD",
    ),
    _po(
        "SYN-P-002",
        "SYN-PO-002",
        "SYN-AAA",
        "SYN-REQ-002",
        "2026-01-07",
        "2026-01-10",
        "OPEN",
        "50.0000",
        "USD",
    ),
    _po(
        "SYN-P-003",
        "SYN-PO-003",
        "SYN-BBB",
        None,
        "2026-01-09",
        "2026-01-20",
        "OPEN",
        "200.0000",
        "EUR",
    ),
    _po(
        "SYN-P-004",
        "SYN-PO-004",
        "SYN-CCC",
        "SYN-REQ-004",
        "2026-02-06",
        "2026-02-20",
        "DELIVERED",
        "300.0000",
        "EUR",
    ),
    _po(
        "SYN-P-005",
        "SYN-PO-005",
        "SYN-AAA",
        "SYN-REQ-005",
        "2026-02-13",
        "2026-02-25",
        "PARTIALLY_DELIVERED",
        "80.0000",
        "USD",
    ),
    _po(
        "SYN-P-006",
        "SYN-PO-006",
        "SYN-DDD",
        "SYN-REQ-008",
        "2026-03-05",
        "2026-03-15",
        "CANCELLED",
        "500.0000",
        "EUR",
    ),
    _po(
        "SYN-P-007",
        "SYN-PO-007",
        "SYN-AAA",
        "SYN-REQ-009",
        "2026-03-11",
        "2026-03-18",
        "OPEN",
        "66.0000",
        "USD",
    ),
    _po(
        "SYN-P-008",
        "SYN-PO-008",
        "SYN-BBB",
        "SYN-REQ-011",
        "2026-04-04",
        "2026-04-30",
        "DELIVERED",
        "150.0000",
        "EUR",
    ),
    _po(
        "SYN-P-009",
        "SYN-PO-009",
        "SYN-PAIR",
        "SYN-REQ-012",
        "2026-04-09",
        "2026-04-19",
        "OPEN",
        "77.0000",
        "EUR",
    ),
    _po(
        "SYN-P-010",
        "SYN-PO-010",
        "SYN-DDD",
        "SYN-REQ-013",
        "2026-05-05",
        "2026-05-20",
        "OPEN",
        "999.0000",
        "EUR",
    ),
    _po(
        "SYN-P-011",
        "SYN-PO-011",
        "SYN-AAA",
        "SYN-REQ-014",
        "2026-05-09",
        "2026-05-25",
        "CANCELLED",
        "45.0000",
        "USD",
    ),
    _po(
        "SYN-P-012",
        "SYN-PO-012",
        "SYN-BBB",
        "SYN-REQ-015",
        "2026-06-05",
        "2026-06-30",
        "OPEN",
        "210.0000",
        "EUR",
    ),
    _po(
        "SYN-P-013",
        "SYN-PO-013",
        "SYN-AAA",
        "SYN-REQ-016",
        "2026-06-06",
        "2026-06-20",
        "DELIVERED",
        "36.0000",
        "USD",
    ),
)


def _del(ext: str, po: str, delivered: str | None, qty: str, unit: str | None) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": ext,
        "po_number": po,
        "quantity": qty,
        "updated_at": f"{delivered or '2026-04-10'}{_TS}",
        "data_origin": "synthetic",
    }
    if delivered is not None:
        row["delivered_on"] = delivered
    if unit is not None:
        row["unit"] = unit
    return row


DELIVERIES: Final[tuple[dict[str, Any], ...]] = (
    _del("SYN-D-001", "SYN-PO-001", "2026-01-14", "10.0000", "PCS"),  # on time, lead 8
    _del(
        "SYN-D-002", "SYN-PO-002", "2026-01-12", "5.0000", None
    ),  # late 2, lead 5, WARNING (no unit)
    _del("SYN-D-004", "SYN-PO-004", "2026-02-20", "4.0000", "PCS"),  # on time (equal), lead 14
    _del("SYN-D-005", "SYN-PO-005", "2026-02-24", "2.0000", "PCS"),  # on time, lead 11, partial PO
    _del("SYN-D-007", "SYN-PO-007", "2026-03-20", "1.0000", "PCS"),  # late 2, lead 9
    _del("SYN-D-008A", "SYN-PO-008", None, "3.0000", "PCS"),  # missing actual date (unmeasurable)
    _del("SYN-D-008B", "SYN-PO-008", "2026-04-15", "3.0000", "PCS"),  # on time, lead 11
    _del("SYN-D-009", "SYN-PO-009", "2026-04-19", "7.0000", "PCS"),  # on time, lead 10
    _del("SYN-D-012", "SYN-PO-012", "2026-06-10", "9.0000", "PCS"),  # on time, lead 5
    _del("SYN-D-013", "SYN-PO-013", "2026-06-25", "6.0000", "PCS"),  # late 5, lead 19
)

ERP_PAYLOADS: Final[Mapping[str, tuple[dict[str, Any], ...]]] = {
    "supplier": SUPPLIERS_ERP,
    "requisition": REQUISITIONS,
    "quote": QUOTES,
    "purchase_order": PURCHASE_ORDERS,
    "delivery": DELIVERIES,
}

SUPPLIER_CODES: Final[tuple[str, ...]] = ("SYN-AAA", "SYN-BBB", "SYN-CCC", "SYN-DDD", "SYN-PAIR")
QUOTE_XLSX_HEADERS: Final[tuple[str, ...]] = (
    "id",
    "requisition_no",
    "supplier_code",
    "amount",
    "currency",
    "quoted_on",
    "lead_time_days",
    "updated_at",
)


def erp_payloads() -> dict[str, list[dict[str, Any]]]:
    """Return deep-enough copies so transports/tests cannot mutate inventory."""
    return {entity: [dict(row) for row in rows] for entity, rows in ERP_PAYLOADS.items()}


def suppliers_csv_bytes() -> bytes:
    """Serialize the ``supplier_file`` CSV stream (fixed column order)."""
    buffer = StringIO(newline="")
    writer = csv.DictWriter(
        buffer,
        fieldnames=["supplier_code", "name", "created_at", "data_origin"],
        lineterminator="\n",
    )
    writer.writeheader()
    for row in SUPPLIERS_CSV_ROWS:
        writer.writerow(row)
    return buffer.getvalue().encode("utf-8")


def quotes_xlsx_bytes() -> bytes:
    """Serialize quotes as a deterministic XLSX workbook (fixed doc properties)."""
    wb = openpyxl.Workbook()
    props = wb.properties
    props.creator = "BOPF SDD007"
    props.created = datetime(2026, 1, 1, tzinfo=UTC)
    props.modified = datetime(2026, 1, 1, tzinfo=UTC)
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(list(QUOTE_XLSX_HEADERS))
    for row in QUOTES:
        ws.append([row.get(header) for header in QUOTE_XLSX_HEADERS])
    buffer = BytesIO()
    wb.save(buffer)
    wb.close()
    return buffer.getvalue()


def _json_response(status_code: int, payload: Mapping[str, Any]) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        headers={"content-type": "application/json"},
        content=json.dumps(payload).encode("utf-8"),
    )


def build_m3_erp_transport(
    payloads: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> httpx.MockTransport:
    """ERP stub transport (``erp_stub`` token/routes) serving the M3 inventory."""
    data = erp_payloads() if payloads is None else {k: list(v) for k, v in payloads.items()}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization", "") != f"Bearer {STUB_TOKEN}":
            return _json_response(401, {"error": "unauthorized"})
        entity_type = next(
            (
                candidate
                for candidate, route in ENTITY_ROUTES.items()
                if request.url.path == f"{STUB_BASE_PATH}{route}"
            ),
            None,
        )
        if entity_type is None:
            return _json_response(404, {"error": "unknown route"})
        try:
            page = int(request.url.params.get("page", "1"))
            page_size = int(request.url.params.get("page_size", "25"))
        except ValueError:
            return _json_response(400, {"error": "invalid pagination parameters"})
        if page < 1 or page_size < 1:
            return _json_response(400, {"error": "invalid pagination parameters"})
        items = data.get(entity_type, [])
        start = (page - 1) * page_size
        end = start + page_size
        return _json_response(
            200,
            {
                "items": list(items[start:end]),
                "page": page,
                "page_size": page_size,
                "total": len(items),
                "next_page": page + 1 if end < len(items) else None,
            },
        )

    return httpx.MockTransport(handler)
