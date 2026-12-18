"""Read-only synthetic dataset and manifest adapter tests (SDD 004).

Governed by:
- SDD 004 FR-ML-02, FR-ML-03, FR-ML-07, FR-ML-08, FR-ML-09; AC-02, AC-04.
- SDD 001 synthetic dataset/manifest and SDD 002/003 eligibility semantics.
- INV-006, INV-010, INV-014: read-only, deterministic, label-free observations.

The CSV schema has no validation/reconciliation status columns, so every
loaded row is curated as VALID/CONFIRMED (matching the synthetic generator);
quarantine and reconciliation-status paths live in the extraction suite.
"""

from __future__ import annotations

import ast
import csv
import json
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.modules.sourcing.anomaly import UseCase, measure
from app.modules.sourcing.anomaly_evaluation.config import EvaluationDataError
from app.modules.sourcing.anomaly_evaluation.dataset import (
    SyntheticDataset,
    load_synthetic_dataset,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIPPED_DATASET = REPO_ROOT / "data" / "synthetic" / "generated"
SHIPPED_MANIFEST = REPO_ROOT / "data" / "synthetic" / "manifest.json"
DATASET_MODULE = (
    REPO_ROOT / "src" / "app" / "modules" / "sourcing" / "anomaly_evaluation" / "dataset.py"
)

_TS = "2026-01-01T00:00:00+00:00"
_HEADERS: dict[str, tuple[str, ...]] = {
    "suppliers.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "name",
        "country",
        "category",
    ),
    "requisitions.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "requisition_no",
        "supplier_code",
        "requested_on",
        "needed_by",
        "status",
    ),
    "quotes.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "quote_no",
        "requisition_no",
        "supplier_code",
        "quoted_on",
        "amount",
        "currency",
        "valid_until",
    ),
    "purchase_orders.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "po_number",
        "requisition_no",
        "supplier_code",
        "ordered_on",
        "committed_delivery_date",
        "amount",
        "currency",
        "status",
    ),
    "deliveries.csv": (
        "record_id",
        "source_timestamp",
        "data_origin",
        "delivery_no",
        "po_number",
        "delivered_on",
        "quantity",
        "unit",
    ),
}


def _base_row(**values: str) -> dict[str, str]:
    row = {
        "source_timestamp": _TS,
        "data_origin": "synthetic",
    }
    row.update(values)
    return row


def _fixture_rows() -> dict[str, list[dict[str, str]]]:
    return {
        "suppliers.csv": [
            _base_row(
                record_id="SUP-REC-1",
                name="Supplier One",
                country="ES",
                category="CAT-A",
            ),
            _base_row(
                record_id="SUP-REC-2",
                name="Supplier Two",
                country="ES",
                category="CAT-B",
            ),
        ],
        "requisitions.csv": [
            _base_row(
                record_id=f"REQ-REC-{index}",
                requisition_no=f"REQ-{index}",
                supplier_code="SUP-REC-1",
                requested_on="2026-01-02",
                needed_by="2026-01-20",
                status="APPROVED",
            )
            for index in range(1, 7)
        ],
        "quotes.csv": [
            _base_row(
                record_id="Q-REC-1",
                quote_no="Q-1",
                requisition_no="REQ-1",
                supplier_code="SUP-REC-1",
                quoted_on="2026-01-05",
                amount="100",
                currency="USD",
                valid_until="2026-02-01",
            ),
            _base_row(
                record_id="Q-REC-2A",
                quote_no="Q-2A",
                requisition_no="REQ-2",
                supplier_code="SUP-REC-1",
                quoted_on="2026-01-05",
                amount="110",
                currency="USD",
                valid_until="2026-02-01",
            ),
            _base_row(
                record_id="Q-REC-2B",
                quote_no="Q-2B",
                requisition_no="REQ-2",
                supplier_code="SUP-REC-1",
                quoted_on="2026-01-05",
                amount="120",
                currency="USD",
                valid_until="2026-02-01",
            ),
            _base_row(
                record_id="Q-REC-3",
                quote_no="Q-3",
                requisition_no="REQ-3",
                supplier_code="SUP-REC-1",
                quoted_on="2026-01-05",
                amount="0",
                currency="USD",
                valid_until="2026-02-01",
            ),
            _base_row(
                record_id="Q-REC-4",
                quote_no="Q-4",
                requisition_no="REQ-4",
                supplier_code="SUP-REC-1",
                quoted_on="2026-01-05",
                amount="100",
                currency="USD",
                valid_until="2026-02-01",
            ),
            _base_row(
                record_id="Q-REC-5",
                quote_no="Q-5",
                requisition_no="REQ-5",
                supplier_code="SUP-REC-1",
                quoted_on="2026-01-05",
                amount="100",
                currency="EUR",
                valid_until="2026-02-01",
            ),
            _base_row(
                record_id="Q-MISSING-DATE",
                quote_no="Q-MD",
                requisition_no="REQ-6",
                supplier_code="SUP-REC-1",
                quoted_on="",
                amount="100",
                currency="USD",
                valid_until="2026-02-01",
            ),
            _base_row(
                record_id="Q-UNLINKED",
                quote_no="Q-UL",
                requisition_no="",
                supplier_code="SUP-REC-1",
                quoted_on="2026-01-05",
                amount="100",
                currency="USD",
                valid_until="2026-02-01",
            ),
        ],
        "purchase_orders.csv": [
            _base_row(
                record_id="PO-REC-1",
                po_number="PO-1",
                requisition_no="REQ-1",
                supplier_code="SUP-REC-1",
                ordered_on="2026-01-06",
                committed_delivery_date="2026-01-15",
                amount="120",
                currency="USD",
                status="CLOSED",
            ),
            _base_row(
                record_id="PO-REC-2",
                po_number="PO-2",
                requisition_no="REQ-2",
                supplier_code="SUP-REC-1",
                ordered_on="2026-01-06",
                committed_delivery_date="2026-01-15",
                amount="120",
                currency="USD",
                status="CLOSED",
            ),
            _base_row(
                record_id="PO-REC-3",
                po_number="PO-3",
                requisition_no="REQ-3",
                supplier_code="SUP-REC-1",
                ordered_on="2026-01-06",
                committed_delivery_date="2026-01-15",
                amount="120",
                currency="USD",
                status="CLOSED",
            ),
            _base_row(
                record_id="PO-REC-4",
                po_number="PO-4",
                requisition_no="REQ-4",
                supplier_code="SUP-REC-1",
                ordered_on="2026-01-06",
                committed_delivery_date="2026-01-15",
                amount="120",
                currency="USD",
                status="CANCELLED",
            ),
            _base_row(
                record_id="PO-REC-5",
                po_number="PO-5",
                requisition_no="REQ-5",
                supplier_code="SUP-REC-1",
                ordered_on="2026-01-06",
                committed_delivery_date="2026-01-15",
                amount="120",
                currency="USD",
                status="CLOSED",
            ),
            _base_row(
                record_id="PO-REC-6",
                po_number="PO-6",
                requisition_no="",
                supplier_code="SUP-REC-1",
                ordered_on="2026-01-06",
                committed_delivery_date="2026-01-15",
                amount="120",
                currency="USD",
                status="CLOSED",
            ),
            _base_row(
                record_id="PO-REC-7",
                po_number="PO-7",
                requisition_no="REQ-1",
                supplier_code="SUP-REC-1",
                ordered_on="",
                committed_delivery_date="2026-01-15",
                amount="120",
                currency="USD",
                status="CLOSED",
            ),
            _base_row(
                record_id="PO-REC-8",
                po_number="PO-8",
                requisition_no="REQ-1",
                supplier_code="SUP-REC-1",
                ordered_on="2026-01-06",
                committed_delivery_date="2026-01-15",
                amount="",
                currency="USD",
                status="CLOSED",
            ),
        ],
        "deliveries.csv": [
            _base_row(
                record_id="DLV-REC-1",
                delivery_no="DLV-1",
                po_number="PO-1",
                delivered_on="2026-01-14",
                quantity="10",
                unit="EA",
            ),
            _base_row(
                record_id="DLV-REC-2",
                delivery_no="DLV-2",
                po_number="PO-UNKNOWN",
                delivered_on="2026-01-14",
                quantity="10",
                unit="EA",
            ),
            _base_row(
                record_id="DLV-REC-3",
                delivery_no="DLV-3",
                po_number="PO-1",
                delivered_on="",
                quantity="10",
                unit="EA",
            ),
            _base_row(
                record_id="DLV-REC-4",
                delivery_no="DLV-4",
                po_number="PO-1",
                delivered_on="2026-01-10",
                quantity="10",
                unit="EA",
            ),
        ],
    }


def _fixture_anomalies() -> list[dict[str, str]]:
    return [
        {
            "use_case": "price_deviation",
            "entity": "purchase_order",
            "key": "PO-1",
            "magnitude": "strong",
            "severity": "HIGH",
            "metric": "price_deviation",
            "supplier_code": "SUP-1",
        },
        {
            "use_case": "price_deviation",
            "entity": "purchase_order",
            "key": "PO-2",
            "magnitude": "strong",
            "severity": "MEDIUM",
            "metric": "price_deviation",
            "supplier_code": "SUP-1",
        },
        {
            "use_case": "lead_time",
            "entity": "delivery",
            "key": "DLV-1",
            "magnitude": "strong",
            "severity": "HIGH",
            "metric": "delay_days",
            "supplier_code": "SUP-1",
        },
    ]


def _manifest(
    rows: dict[str, list[dict[str, str]]],
    *,
    anomalies: Sequence[object] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": "5",
        "dataset_id": "synthetic-test-001",
        "source_id": "synthetic",
        "synthetic_prefix": "SYN",
        "parameters_hash": "a" * 64,
        "parameters": {
            "period_start": "2025-01",
            "period_end": "2026-01",
            "seed": 20261214,
        },
        "counts": {
            "supplier": len(rows["suppliers.csv"]),
            "requisition": len(rows["requisitions.csv"]),
            "quote": len(rows["quotes.csv"]),
            "purchase_order": len(rows["purchase_orders.csv"]),
            "delivery": len(rows["deliveries.csv"]),
        },
        "anomalies": list(_fixture_anomalies() if anomalies is None else anomalies),
    }


def _write_dataset(
    tmp_path: Path,
    *,
    rows: dict[str, list[dict[str, str]]] | None = None,
    manifest: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    dataset_dir = tmp_path / "generated"
    dataset_dir.mkdir()
    row_data = _fixture_rows() if rows is None else rows
    for filename, headers in _HEADERS.items():
        with (dataset_dir / filename).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers)
            writer.writeheader()
            for row in row_data[filename]:
                writer.writerow({header: row.get(header, "") for header in headers})
    manifest_path = tmp_path / "manifest.json"
    manifest_payload = _manifest(row_data) if manifest is None else manifest
    manifest_path.write_text(json.dumps(manifest_payload), encoding="utf-8")
    return dataset_dir, manifest_path


def _expect_error(dataset_dir: Path, manifest_path: Path, code: str) -> None:
    with pytest.raises(EvaluationDataError) as excinfo:
        load_synthetic_dataset(dataset_dir, manifest_path)
    assert excinfo.value.code == code


# ---------------------------------------------------------------------------
# Shipped synthetic dataset fixture
# ---------------------------------------------------------------------------


def test_shipped_synthetic_dataset_loads_read_only_with_provenance() -> None:
    dataset = load_synthetic_dataset(SHIPPED_DATASET, SHIPPED_MANIFEST)

    assert isinstance(dataset, SyntheticDataset)
    assert dataset.dataset_id
    assert len(dataset.manifest_parameters_hash) > 0
    assert len(dataset.history_months) == 18
    assert dataset.history_months[0] == date(2025, 6, 1)
    assert dataset.history_months[-1] == date(2026, 11, 1)
    assert set(dataset.eligible_counts) == set(UseCase)
    assert all(count > 0 for count in dataset.eligible_counts.values())
    for use_case in UseCase:
        assert dataset.eligible_counts[use_case] <= dataset.total_candidate_counts[use_case]
        assert dataset.ineligible_exclusions(use_case) == (
            dataset.total_candidate_counts[use_case] - dataset.eligible_counts[use_case]
        )
    assert dataset.anomaly_keys
    first_label = next(iter(dataset.anomaly_keys))
    assert first_label in dataset.anomaly_keys


def test_shipped_manifest_anomaly_keys_all_map_to_dataset_records() -> None:
    dataset = load_synthetic_dataset(SHIPPED_DATASET, SHIPPED_MANIFEST)
    manifest = json.loads(SHIPPED_MANIFEST.read_text(encoding="utf-8"))

    manifest_keys = {(UseCase(entry["use_case"]), entry["key"]) for entry in manifest["anomalies"]}
    assert dataset.anomaly_keys == manifest_keys


# ---------------------------------------------------------------------------
# Eligibility, labels, and exclusion accounting on a focused fixture
# ---------------------------------------------------------------------------


def test_fixture_eligibility_exclusions_and_label_alignment(tmp_path: Path) -> None:
    dataset_dir, manifest_path = _write_dataset(tmp_path)

    dataset = load_synthetic_dataset(dataset_dir, manifest_path)

    assert dataset.history_months == tuple(date(2025, month, 1) for month in range(1, 13)) + (
        date(2026, 1, 1),
    )
    # price_deviation: only PO-REC-1 is measurable. PO-REC-2 ambiguous
    # quotes, PO-REC-3 zero quote (unmeasurable), PO-REC-4 cancelled,
    # PO-REC-5 currency mismatch, PO-REC-6 unlinked, PO-REC-7 missing
    # ordered_on, PO-REC-8 missing amount are all excluded.
    assert dataset.total_candidate_counts[UseCase.PRICE_DEVIATION] == 8
    assert dataset.eligible_counts[UseCase.PRICE_DEVIATION] == 1
    assert dataset.ineligible_exclusions(UseCase.PRICE_DEVIATION) == 7
    # lead_time: DLV-REC-1 and DLV-REC-4 are eligible; unlinked and
    # missing delivered_on deliveries are excluded.
    assert dataset.total_candidate_counts[UseCase.LEAD_TIME] == 4
    assert dataset.eligible_counts[UseCase.LEAD_TIME] == 2
    assert dataset.ineligible_exclusions(UseCase.LEAD_TIME) == 2
    # response_time: six quotes have dates and links; missing date and
    # unlinked quote are excluded.
    assert dataset.total_candidate_counts[UseCase.RESPONSE_TIME] == 8
    assert dataset.eligible_counts[UseCase.RESPONSE_TIME] == 6
    assert dataset.ineligible_exclusions(UseCase.RESPONSE_TIME) == 2

    assert dataset.label_for(UseCase.PRICE_DEVIATION, "PO-REC-1") is True
    assert dataset.label_for(UseCase.PRICE_DEVIATION, "PO-REC-3") is False
    assert dataset.label_for(UseCase.LEAD_TIME, "DLV-REC-1") is True
    assert dataset.label_for(UseCase.LEAD_TIME, "DLV-REC-4") is False
    assert dataset.label_for(UseCase.RESPONSE_TIME, "Q-REC-1") is False


def test_zero_quote_is_extracted_but_unmeasurable_and_counted_as_excluded(
    tmp_path: Path,
) -> None:
    dataset_dir, manifest_path = _write_dataset(tmp_path)

    dataset = load_synthetic_dataset(dataset_dir, manifest_path)
    extracted = dataset.extract(date(2026, 1, 1))
    price_observations = {
        item.observation.entity_id: item.observation for item in extracted.price_deviation
    }

    assert "PO-REC-3" in price_observations
    assert measure(UseCase.PRICE_DEVIATION, price_observations["PO-REC-3"]) is None
    assert measure(UseCase.PRICE_DEVIATION, price_observations["PO-REC-1"]) == Decimal("0.2")
    measurable_price_ids = {
        item.observation.entity_id
        for item in extracted.price_deviation
        if measure(UseCase.PRICE_DEVIATION, item.observation) is not None
    }
    assert measurable_price_ids == {"PO-REC-1"}
    assert dataset.eligible_counts[UseCase.PRICE_DEVIATION] == 1
    assert dataset.ineligible_exclusions(UseCase.PRICE_DEVIATION) == 7


def test_ineligible_record_label_never_attaches_to_eligible_records(
    tmp_path: Path,
) -> None:
    dataset_dir, manifest_path = _write_dataset(tmp_path)

    dataset = load_synthetic_dataset(dataset_dir, manifest_path)

    assert (UseCase.PRICE_DEVIATION, "PO-2") in dataset.anomaly_keys
    assert dataset.label_for(UseCase.PRICE_DEVIATION, "PO-REC-1") is True
    assert dataset.label_for(UseCase.PRICE_DEVIATION, "PO-REC-3") is False
    assert dataset.label_for(UseCase.LEAD_TIME, "DLV-REC-4") is False


def test_dataset_extraction_returns_label_free_observations(tmp_path: Path) -> None:
    dataset_dir, manifest_path = _write_dataset(tmp_path)
    dataset = load_synthetic_dataset(dataset_dir, manifest_path)

    extracted = dataset.extract(date(2026, 1, 1))

    assert not hasattr(extracted.price_deviation[0].observation, "label")
    assert all(not hasattr(item.observation, "label") for item in extracted.price_deviation)


# ---------------------------------------------------------------------------
# Fail-closed dataset and manifest validation
# ---------------------------------------------------------------------------


def test_missing_dataset_file_fails_closed(tmp_path: Path) -> None:
    dataset_dir, manifest_path = _write_dataset(tmp_path)
    (dataset_dir / "suppliers.csv").unlink()

    _expect_error(dataset_dir, manifest_path, "EVALUATION_DATASET_MISSING")


def test_missing_manifest_file_fails_closed(tmp_path: Path) -> None:
    dataset_dir, manifest_path = _write_dataset(tmp_path)

    _expect_error(dataset_dir, tmp_path / "absent.json", "EVALUATION_MANIFEST_MISSING")


def test_malformed_manifest_json_fails_closed(tmp_path: Path) -> None:
    dataset_dir, manifest_path = _write_dataset(tmp_path)
    manifest_path.write_text("{not json", encoding="utf-8")

    _expect_error(dataset_dir, manifest_path, "EVALUATION_MANIFEST_MALFORMED")


def test_manifest_top_level_must_be_an_object(tmp_path: Path) -> None:
    dataset_dir, manifest_path = _write_dataset(tmp_path)
    manifest_path.write_text("[]", encoding="utf-8")

    _expect_error(dataset_dir, manifest_path, "EVALUATION_MANIFEST_INVALID")


@pytest.mark.parametrize(
    "missing", ["dataset_id", "parameters_hash", "counts", "anomalies", "parameters"]
)
def test_manifest_requires_identity_and_metadata(tmp_path: Path, missing: str) -> None:
    rows = _fixture_rows()
    manifest = _manifest(rows)
    del manifest[missing]
    dataset_dir, manifest_path = _write_dataset(tmp_path, manifest=manifest)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_MANIFEST_INVALID")


@pytest.mark.parametrize(
    "mutation",
    [
        {"dataset_id": ""},
        {"dataset_id": 12},
        {"parameters_hash": ""},
        {"parameters_hash": None},
        {"counts": []},
        {"anomalies": {}},
        {"parameters": []},
        {"parameters": {"period_start": "2025-13", "period_end": "2026-01"}},
        {"parameters": {"period_start": "2026-02", "period_end": "2026-01"}},
        {"parameters": {"period_end": "2026-01"}},
    ],
)
def test_manifest_metadata_validation_is_atomic(
    tmp_path: Path, mutation: dict[str, object]
) -> None:
    rows = _fixture_rows()
    manifest = _manifest(rows)
    manifest.update(mutation)
    dataset_dir, manifest_path = _write_dataset(tmp_path, manifest=manifest)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_MANIFEST_INVALID")


def test_manifest_counts_must_match_csv_rows(tmp_path: Path) -> None:
    rows = _fixture_rows()
    manifest = _manifest(rows)
    manifest["counts"]["quote"] += 1
    dataset_dir, manifest_path = _write_dataset(tmp_path, manifest=manifest)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_DATASET_MISMATCH")


@pytest.mark.parametrize(
    "mutation",
    [
        {"counts": {"supplier": 2}},
        {"counts": {**_manifest(_fixture_rows())["counts"], "unknown": 1}},
        {"counts": {**_manifest(_fixture_rows())["counts"], "quote": True}},
        {"counts": {**_manifest(_fixture_rows())["counts"], "quote": -1}},
        {"counts": {**_manifest(_fixture_rows())["counts"], "quote": "8"}},
    ],
)
def test_manifest_counts_shape_is_validated(tmp_path: Path, mutation: dict[str, object]) -> None:
    manifest = _manifest(_fixture_rows())
    manifest.update(mutation)
    dataset_dir, manifest_path = _write_dataset(tmp_path, manifest=manifest)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_MANIFEST_INVALID")


def test_csv_header_mismatch_fails_closed(tmp_path: Path) -> None:
    dataset_dir, manifest_path = _write_dataset(tmp_path)
    (dataset_dir / "suppliers.csv").write_text(
        "record_id,source_timestamp,data_origin,name,country\n"
        "SUP-REC-1,2026-01-01T00:00:00Z,synthetic,One,ES\n",
        encoding="utf-8",
    )

    _expect_error(dataset_dir, manifest_path, "EVALUATION_DATASET_INVALID")


def test_non_synthetic_origin_is_rejected(tmp_path: Path) -> None:
    rows = _fixture_rows()
    rows["suppliers.csv"][0]["data_origin"] = "production"
    dataset_dir, manifest_path = _write_dataset(tmp_path, rows=rows)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_DATASET_NON_SYNTHETIC")


def test_missing_source_timestamp_is_rejected(tmp_path: Path) -> None:
    rows = _fixture_rows()
    rows["suppliers.csv"][0]["source_timestamp"] = ""
    dataset_dir, manifest_path = _write_dataset(tmp_path, rows=rows)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_DATASET_MALFORMED")


def test_missing_required_record_id_is_rejected(tmp_path: Path) -> None:
    rows = _fixture_rows()
    rows["suppliers.csv"][0]["record_id"] = ""
    dataset_dir, manifest_path = _write_dataset(tmp_path, rows=rows)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_DATASET_MALFORMED")


@pytest.mark.parametrize(
    ("filename", "row_index", "field", "value"),
    [
        ("quotes.csv", 0, "quoted_on", "not-a-date"),
        ("quotes.csv", 0, "amount", "not-a-number"),
        ("purchase_orders.csv", 0, "committed_delivery_date", "2026-99-99"),
        ("deliveries.csv", 0, "delivered_on", "bad-date"),
    ],
)
def test_malformed_cell_values_fail_closed(
    tmp_path: Path,
    filename: str,
    row_index: int,
    field: str,
    value: str,
) -> None:
    rows = _fixture_rows()
    rows[filename][row_index][field] = value
    dataset_dir, manifest_path = _write_dataset(tmp_path, rows=rows)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_DATASET_MALFORMED")


# ---------------------------------------------------------------------------
# Manifest anomaly-label validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "entry",
    [
        "not-a-dict",
        {"use_case": "price_deviation", "entity": "purchase_order"},
        {"use_case": "price_deviation", "entity": "purchase_order", "key": ""},
        {"use_case": "invented_metric", "entity": "purchase_order", "key": "PO-1"},
        {"use_case": "price_deviation", "entity": "delivery", "key": "PO-1"},
    ],
)
def test_invalid_anomaly_entries_fail_closed(tmp_path: Path, entry: object) -> None:
    manifest = _manifest(_fixture_rows(), anomalies=[entry])
    dataset_dir, manifest_path = _write_dataset(tmp_path, manifest=manifest)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_MANIFEST_INVALID")


def test_duplicate_anomaly_labels_fail_closed(tmp_path: Path) -> None:
    anomalies = _fixture_anomalies()
    anomalies.append(dict(anomalies[0]))
    manifest = _manifest(_fixture_rows(), anomalies=anomalies)
    dataset_dir, manifest_path = _write_dataset(tmp_path, manifest=manifest)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_LABEL_DUPLICATE")


def test_unmatched_anomaly_label_fails_closed(tmp_path: Path) -> None:
    anomalies = _fixture_anomalies()
    anomalies.append(
        {
            "use_case": "price_deviation",
            "entity": "purchase_order",
            "key": "PO-DOES-NOT-EXIST",
            "magnitude": "strong",
            "severity": "HIGH",
            "metric": "price_deviation",
            "supplier_code": "SUP-1",
        }
    )
    manifest = _manifest(_fixture_rows(), anomalies=anomalies)
    dataset_dir, manifest_path = _write_dataset(tmp_path, manifest=manifest)

    _expect_error(dataset_dir, manifest_path, "EVALUATION_LABEL_UNMATCHED")


def test_dataset_module_has_no_database_or_network_imports() -> None:
    tree = ast.parse(DATASET_MODULE.read_text(encoding="utf-8"))
    forbidden = {
        "sqlalchemy",
        "asyncpg",
        "psycopg",
        "fastapi",
        "httpx",
        "requests",
        "socket",
        "urllib",
        "mlflow",
    }
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module.split(".")[0])
    assert imported.isdisjoint(forbidden)
