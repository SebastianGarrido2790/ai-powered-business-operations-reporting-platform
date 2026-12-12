"""SDD 007 Phase 1 self-checks: coverage matrix and build determinism (no DB)."""

from __future__ import annotations

from io import BytesIO

import openpyxl  # type: ignore[import-untyped]
from support import m3_dataset as ds


def test_inventory_prefixes_and_synthetic_origin() -> None:
    for row in ds.SUPPLIERS_ERP:
        assert row["data_origin"] == "synthetic"
        if row["id"] != "SYN-BAD":
            assert row["id"].startswith("SYN-")
    for entity in ("requisition", "quote", "purchase_order", "delivery"):
        for row in ds.ERP_PAYLOADS[entity]:
            assert row["data_origin"] == "synthetic", (entity, row)
    currencies = {row.get("currency") for row in ds.QUOTES} | {
        row.get("currency") for row in ds.PURCHASE_ORDERS
    }
    assert {"USD", "EUR"} <= currencies


def test_coverage_matrix_dimensions() -> None:
    req_statuses = {row.get("status") for row in ds.REQUISITIONS}
    assert "OPEN" in req_statuses and "CLOSED" in req_statuses and None in req_statuses
    po_statuses = {row["status"] for row in ds.PURCHASE_ORDERS}
    assert {"OPEN", "DELIVERED", "CANCELLED", "PARTIALLY_DELIVERED"} <= po_statuses
    # multiple quotes for one requisition, single-quote requisitions, missing
    # price and lead-time present/absent are all represented
    assert sum(1 for q in ds.QUOTES if q["requisition_no"] == "SYN-REQ-001") == 2
    assert any(q.get("amount") is None for q in ds.QUOTES)
    assert any(q.get("lead_time_days") is None for q in ds.QUOTES)
    assert any(q.get("lead_time_days") is not None for q in ds.QUOTES)
    # deliveries: missing actual date; WARNING trigger (quantity without unit)
    assert any(d.get("delivered_on") is None for d in ds.DELIVERIES)
    assert any(d.get("quantity") and d.get("unit") is None for d in ds.DELIVERIES)
    # unresolved supplier + unresolved requisition references
    assert any(r["supplier_code"] == "SYN-MISSING" for r in ds.REQUISITIONS)
    assert any(q["requisition_no"] == "SYN-REQ-MISSING" for q in ds.QUOTES)
    # ambiguous: duplicate requisition_number, one quote referencing it
    assert sum(1 for r in ds.REQUISITIONS if r["requisition_no"] == "SYN-REQ-DUP") == 2
    assert sum(1 for q in ds.QUOTES if q["requisition_no"] == "SYN-REQ-DUP") == 1
    # source-qualified pair: SYN-PAIR in both ERP and CSV streams
    assert any(s["id"] == "SYN-PAIR" for s in ds.SUPPLIERS_ERP)
    assert any(s["supplier_code"] == "SYN-PAIR" for s in ds.SUPPLIERS_CSV_ROWS)
    # six consecutive months relative to the fixed cutoff
    assert ds.DATA_CUTOFF_AT.date().isoformat() == "2026-06-30"
    assert len(ds.PERIOD_MONTHS) == 6
    # inactive supplier-period: SYN-CCC has February activity only
    assert not any(
        row.get("supplier_code") == "SYN-CCC" and row.get("quoted_on", "") >= "2026-03"
        for row in ds.QUOTES
    )


def test_two_builds_produce_identical_bytes() -> None:
    assert ds.suppliers_csv_bytes() == ds.suppliers_csv_bytes()
    assert ds.erp_payloads() == ds.erp_payloads()
    first, second = ds.quotes_xlsx_bytes(), ds.quotes_xlsx_bytes()

    def rows(blob: bytes) -> list[tuple[object, ...]]:
        wb = openpyxl.load_workbook(BytesIO(blob), read_only=True)
        ws = wb.active
        assert ws is not None
        values = [tuple(row) for row in ws.iter_rows(values_only=True)]
        wb.close()
        return values

    assert rows(first) == rows(second)
    parsed = rows(first)
    assert parsed[0] == ds.QUOTE_XLSX_HEADERS
    assert len(parsed) == 1 + len(ds.QUOTES)
