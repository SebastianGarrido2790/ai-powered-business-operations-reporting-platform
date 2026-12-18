"""Read-only synthetic dataset and manifest adapter for offline evaluation.

Governed by:
- SDD 004 FR-ML-02, FR-ML-03, FR-ML-07, FR-ML-08, FR-ML-09; AC-02, AC-04.
- SDD 001 committed synthetic dataset and manifest; SDD 002/003 eligibility.
- M4-D01/D-02: consume the dataset/manifest without modifying them.
- INV-006, INV-010, INV-014: no database writes, no network, deterministic
  in-memory snapshot, provenance retained.

Only generated synthetic CSVs and the committed manifest are read. The adapter
builds the same typed curated rows used by the KPI/baseline layers and reuses
``anomaly_runtime.extraction.extract_observations`` for eligibility parity.
Ground-truth labels never enter observations or model features.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Final

from app.modules.sourcing.analytics.inputs import CuratedInputs, DocumentNumbers
from app.modules.sourcing.anomaly import (
    ENTITY_TYPE_BY_USE_CASE,
    Observation,
    UseCase,
    measure,
)
from app.modules.sourcing.anomaly_runtime.extraction import (
    ExtractedObservations,
    extract_observations,
)
from app.modules.sourcing.kpi.inputs import (
    DeliveryRow,
    KpiInputsSnapshot,
    PurchaseOrderRow,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
)
from app.modules.sourcing.kpi.types import ReconciliationStatus, ValidationStatus

from .config import EvaluationDataError

_CSV_HEADERS: Final[Mapping[str, tuple[str, ...]]] = {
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
_MANIFEST_COUNTS: Final[Mapping[str, str]] = {
    "supplier": "suppliers.csv",
    "requisition": "requisitions.csv",
    "quote": "quotes.csv",
    "purchase_order": "purchase_orders.csv",
    "delivery": "deliveries.csv",
}
_TOTAL_CANDIDATE_ENTITY: Final[Mapping[UseCase, str]] = {
    UseCase.PRICE_DEVIATION: "purchase_order",
    UseCase.LEAD_TIME: "delivery",
    UseCase.RESPONSE_TIME: "quote",
}


@dataclass(frozen=True)
class SyntheticDataset:
    """In-memory read-only snapshot, labels, and provenance for evaluation."""

    curated: CuratedInputs
    anomaly_keys: frozenset[tuple[UseCase, str]]
    business_keys: Mapping[tuple[UseCase, str], str]
    dataset_id: str
    manifest_parameters_hash: str
    history_months: tuple[date, ...]
    eligible_counts: Mapping[UseCase, int]
    total_candidate_counts: Mapping[UseCase, int]

    def extract(self, detection_month: date) -> ExtractedObservations:
        """Extract eligible observations for one detection month and window."""
        return extract_observations(self.curated, detection_month)

    def label_for(self, use_case: UseCase, entity_id: str) -> bool:
        """Return manifest label: anomaly key present -> positive, else negative."""
        key = self.business_keys.get((use_case, entity_id))
        if key is None:
            raise EvaluationDataError(
                "An eligible evaluation record has no manifest business key.",
                code="EVALUATION_DATASET_INVALID",
            )
        return (use_case, key) in self.anomaly_keys

    def ineligible_exclusions(self, use_case: UseCase) -> int:
        """Count dataset candidate rows excluded before baseline matching."""
        return self.total_candidate_counts[use_case] - self.eligible_counts[use_case]

    def next_detection_month(self, month: date) -> date:
        """Return the first day of the calendar month immediately after ``month``."""
        if month.month == 12:
            return date(month.year + 1, 1, 1)
        return date(month.year, month.month + 1, 1)


def load_synthetic_dataset(dataset_dir: Path, manifest_path: Path) -> SyntheticDataset:
    """Load generated synthetic CSVs and committed manifest read-only."""
    rows_by_file: dict[str, list[dict[str, str]]] = {}
    for filename, headers in _CSV_HEADERS.items():
        rows_by_file[filename] = _read_csv(dataset_dir / filename, headers)
    manifest = _read_manifest(manifest_path)
    _validate_manifest_counts(manifest, rows_by_file)
    history_months = _manifest_months(manifest)
    anomaly_keys = _validate_anomalies(manifest)

    suppliers = rows_by_file["suppliers.csv"]
    requisitions = rows_by_file["requisitions.csv"]
    quotes = rows_by_file["quotes.csv"]
    purchase_orders = rows_by_file["purchase_orders.csv"]
    deliveries = rows_by_file["deliveries.csv"]

    req_ids_by_no = {
        _required(row, "requisition_no"): _required(row, "record_id") for row in requisitions
    }
    po_ids_by_no = {
        _required(row, "po_number"): _required(row, "record_id") for row in purchase_orders
    }

    snapshots = KpiInputsSnapshot(
        suppliers=[_supplier_row(row) for row in suppliers],
        requisitions=[_requisition_row(row, req_ids_by_no) for row in requisitions],
        quotes=[_quote_row(row, req_ids_by_no) for row in quotes],
        purchase_orders=[_purchase_order_row(row, req_ids_by_no) for row in purchase_orders],
        deliveries=[_delivery_row(row, po_ids_by_no) for row in deliveries],
    )
    curated = CuratedInputs(
        snapshot=snapshots,
        numbers=_document_numbers(
            requisitions=requisitions,
            quotes=quotes,
            purchase_orders=purchase_orders,
            deliveries=deliveries,
        ),
        quarantined_records=(),
        warning_by_entity={},
        unresolved_by_entity={},
        ambiguous_by_entity={},
    )

    business_keys: dict[tuple[UseCase, str], str] = {}
    for row in purchase_orders:
        business_keys[(UseCase.PRICE_DEVIATION, _required(row, "record_id"))] = _required(
            row, "po_number"
        )
    for row in deliveries:
        business_keys[(UseCase.LEAD_TIME, _required(row, "record_id"))] = _required(
            row, "delivery_no"
        )
    for row in quotes:
        business_keys[(UseCase.RESPONSE_TIME, _required(row, "record_id"))] = _required(
            row, "quote_no"
        )

    all_observations = _collect_all_eligible(curated, history_months)
    eligible_counts: dict[UseCase, int] = {}
    for use_case in UseCase:
        observations = all_observations[use_case]
        entity_ids = {observation.entity_id for observation in observations}
        eligible_counts[use_case] = len(entity_ids)
        for entity_id in entity_ids:
            if (use_case, entity_id) not in business_keys:
                raise EvaluationDataError(
                    "An eligible evaluation record has no manifest business key.",
                    code="EVALUATION_DATASET_INVALID",
                )

    # Every anomaly label must name a record that exists in the dataset for
    # its use case; a label with no matching record is a manifest
    # inconsistency and fails closed. Labels attached to existing but
    # ineligible or out-of-period records are documented edge cases: those
    # records are excluded before matching and are never scored. Eligible
    # records without an anomaly label are valid negative examples.
    known_keys = {(use_case, key) for (use_case, _entity), key in business_keys.items()}
    unmatched = sorted(
        f"{use_case.value}:{key}"
        for use_case, key in anomaly_keys
        if (use_case, key) not in known_keys
    )
    if unmatched:
        raise EvaluationDataError(
            "Manifest anomaly labels do not match any dataset record: " + ", ".join(unmatched[:5]),
            code="EVALUATION_LABEL_UNMATCHED",
        )

    total_candidates = {
        UseCase.PRICE_DEVIATION: len(purchase_orders),
        UseCase.LEAD_TIME: len(deliveries),
        UseCase.RESPONSE_TIME: len(quotes),
    }
    return SyntheticDataset(
        curated=curated,
        anomaly_keys=frozenset(anomaly_keys),
        business_keys=business_keys,
        dataset_id=str(manifest["dataset_id"]),
        manifest_parameters_hash=str(manifest["parameters_hash"]),
        history_months=history_months,
        eligible_counts=eligible_counts,
        total_candidate_counts=total_candidates,
    )


def _read_csv(path: Path, expected_headers: Sequence[str]) -> list[dict[str, str]]:
    if not path.is_file():
        raise EvaluationDataError(
            "Synthetic evaluation dataset file not found.",
            code="EVALUATION_DATASET_MISSING",
        )
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None or tuple(reader.fieldnames) != tuple(expected_headers):
                raise EvaluationDataError(
                    "Synthetic evaluation CSV has unexpected headers.",
                    code="EVALUATION_DATASET_INVALID",
                )
            rows: list[dict[str, str]] = []
            for raw in reader:
                if None in raw or any(value is None for value in raw.values()):
                    raise EvaluationDataError(
                        "Synthetic evaluation CSV row is malformed.",
                        code="EVALUATION_DATASET_MALFORMED",
                    )
                row = {key: str(value) for key, value in raw.items()}
                if _required(row, "data_origin") != "synthetic":
                    raise EvaluationDataError(
                        "Evaluation accepts only synthetic-origin records.",
                        code="EVALUATION_DATASET_NON_SYNTHETIC",
                    )
                if _optional(row, "source_timestamp") is None:
                    raise EvaluationDataError(
                        "Synthetic evaluation CSV row is missing source_timestamp.",
                        code="EVALUATION_DATASET_MALFORMED",
                    )
                rows.append(row)
    except EvaluationDataError:
        raise
    except (OSError, UnicodeError, csv.Error):
        raise EvaluationDataError(
            "Synthetic evaluation CSV could not be read.",
            code="EVALUATION_DATASET_MALFORMED",
        ) from None
    return rows


def _read_manifest(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise EvaluationDataError(
            "Synthetic dataset manifest not found.",
            code="EVALUATION_MANIFEST_MISSING",
        )
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise EvaluationDataError(
            "Synthetic dataset manifest contains malformed JSON.",
            code="EVALUATION_MANIFEST_MALFORMED",
        ) from None
    if not isinstance(raw, dict):
        raise EvaluationDataError(
            "Synthetic dataset manifest must be a JSON object.",
            code="EVALUATION_MANIFEST_INVALID",
        )
    for key in ("dataset_id", "parameters_hash", "counts", "anomalies", "parameters"):
        if key not in raw:
            raise EvaluationDataError(
                "Synthetic dataset manifest is missing required metadata.",
                code="EVALUATION_MANIFEST_INVALID",
            )
    if not isinstance(raw["dataset_id"], str) or not raw["dataset_id"].strip():
        raise EvaluationDataError(
            "Synthetic dataset manifest has an invalid dataset_id.",
            code="EVALUATION_MANIFEST_INVALID",
        )
    if not isinstance(raw["parameters_hash"], str) or not raw["parameters_hash"].strip():
        raise EvaluationDataError(
            "Synthetic dataset manifest has an invalid parameters_hash.",
            code="EVALUATION_MANIFEST_INVALID",
        )
    if not isinstance(raw["counts"], dict) or not isinstance(raw["anomalies"], list):
        raise EvaluationDataError(
            "Synthetic dataset manifest has invalid counts or anomalies.",
            code="EVALUATION_MANIFEST_INVALID",
        )
    if not isinstance(raw["parameters"], dict):
        raise EvaluationDataError(
            "Synthetic dataset manifest has invalid parameters.",
            code="EVALUATION_MANIFEST_INVALID",
        )
    return raw


def _validate_manifest_counts(
    manifest: Mapping[str, Any],
    rows_by_file: Mapping[str, list[dict[str, str]]],
) -> None:
    counts = manifest["counts"]
    assert isinstance(counts, dict)
    if set(counts) != set(_MANIFEST_COUNTS):
        raise EvaluationDataError(
            "Synthetic dataset manifest counts have unexpected entities.",
            code="EVALUATION_MANIFEST_INVALID",
        )
    for entity, filename in _MANIFEST_COUNTS.items():
        value = counts[entity]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise EvaluationDataError(
                "Synthetic dataset manifest count is invalid.",
                code="EVALUATION_MANIFEST_INVALID",
            )
        if value != len(rows_by_file[filename]):
            raise EvaluationDataError(
                "Synthetic dataset CSV row count does not match the manifest.",
                code="EVALUATION_DATASET_MISMATCH",
            )


def _manifest_months(manifest: Mapping[str, Any]) -> tuple[date, ...]:
    parameters = manifest["parameters"]
    assert isinstance(parameters, dict)
    raw_start = parameters.get("period_start")
    raw_end = parameters.get("period_end")
    if not isinstance(raw_start, str) or not isinstance(raw_end, str):
        raise EvaluationDataError(
            "Synthetic dataset manifest is missing period bounds.",
            code="EVALUATION_MANIFEST_INVALID",
        )
    try:
        start = date.fromisoformat(f"{raw_start}-01")
        end = date.fromisoformat(f"{raw_end}-01")
    except ValueError:
        raise EvaluationDataError(
            "Synthetic dataset manifest period bounds are invalid.",
            code="EVALUATION_MANIFEST_INVALID",
        ) from None
    if start > end:
        raise EvaluationDataError(
            "Synthetic dataset manifest period is reversed.",
            code="EVALUATION_MANIFEST_INVALID",
        )
    months: list[date] = []
    current = start
    while current <= end:
        months.append(current)
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)
    return tuple(months)


def _validate_anomalies(manifest: Mapping[str, Any]) -> set[tuple[UseCase, str]]:
    anomalies = manifest["anomalies"]
    if not isinstance(anomalies, list):
        raise EvaluationDataError(
            "Synthetic dataset manifest anomalies must be a list.",
            code="EVALUATION_MANIFEST_INVALID",
        )
    keys: set[tuple[UseCase, str]] = set()
    for entry in anomalies:
        if not isinstance(entry, dict):
            raise EvaluationDataError(
                "Synthetic dataset manifest anomaly entry is invalid.",
                code="EVALUATION_MANIFEST_INVALID",
            )
        raw_use_case = entry.get("use_case")
        raw_entity = entry.get("entity")
        raw_key = entry.get("key")
        if (
            not isinstance(raw_use_case, str)
            or not isinstance(raw_entity, str)
            or not isinstance(raw_key, str)
            or not raw_key
        ):
            raise EvaluationDataError(
                "Synthetic dataset manifest anomaly entry is incomplete.",
                code="EVALUATION_MANIFEST_INVALID",
            )
        try:
            use_case = UseCase(raw_use_case)
        except ValueError:
            raise EvaluationDataError(
                "Synthetic dataset manifest contains an unsupported use case.",
                code="EVALUATION_MANIFEST_INVALID",
            ) from None
        if raw_entity != ENTITY_TYPE_BY_USE_CASE[use_case]:
            raise EvaluationDataError(
                "Synthetic dataset manifest anomaly entity does not match its use case.",
                code="EVALUATION_MANIFEST_INVALID",
            )
        if (use_case, raw_key) in keys:
            raise EvaluationDataError(
                "Synthetic dataset manifest contains duplicate anomaly labels.",
                code="EVALUATION_LABEL_DUPLICATE",
            )
        keys.add((use_case, raw_key))
    return keys


def _collect_all_eligible(
    curated: CuratedInputs,
    history_months: Sequence[date],
) -> dict[UseCase, tuple[Observation, ...]]:
    by_use_case: dict[UseCase, dict[str, Observation]] = {use_case: {} for use_case in UseCase}
    for month in history_months:
        extracted = extract_observations(curated, month)
        for use_case in UseCase:
            for extracted_observation in extracted.for_use_case(use_case):
                observation = extracted_observation.observation
                if measure(use_case, observation) is None:
                    # Unmeasurable records (for example a zero quote amount)
                    # are excluded from matched scoring and reported through
                    # the ineligible exclusion count (FR-ML-09).
                    continue
                by_use_case[use_case][observation.entity_id] = observation
    return {
        use_case: tuple(observations[entity_id] for entity_id in sorted(observations))
        for use_case, observations in by_use_case.items()
    }


def _supplier_row(row: Mapping[str, str]) -> SupplierRow:
    record_id = _required(row, "record_id")
    return SupplierRow(
        id=record_id,
        origin_source_id=record_id,
        origin_external_record_id=record_id,
        name=_optional(row, "name"),
        country=_optional(row, "country"),
        category=_optional(row, "category"),
        validation_status=ValidationStatus.VALID,
        reconciliation_status=ReconciliationStatus.CONFIRMED,
    )


def _requisition_row(
    row: Mapping[str, str],
    req_ids_by_no: Mapping[str, str],
) -> RequisitionRow:
    return RequisitionRow(
        id=_required(row, "record_id"),
        supplier_id=_optional(row, "supplier_code"),
        requested_on=_optional_date(row, "requested_on"),
        status=_optional(row, "status"),
        validation_status=ValidationStatus.VALID,
        reconciliation_status=ReconciliationStatus.CONFIRMED,
    )


def _quote_row(
    row: Mapping[str, str],
    req_ids_by_no: Mapping[str, str],
) -> QuoteRow:
    requisition_no = _optional(row, "requisition_no")
    return QuoteRow(
        id=_required(row, "record_id"),
        supplier_id=_optional(row, "supplier_code"),
        requisition_id=None if requisition_no is None else req_ids_by_no.get(requisition_no),
        quoted_on=_optional_date(row, "quoted_on"),
        lead_time_days=None,
        amount=_optional_decimal(row, "amount"),
        currency=_optional(row, "currency"),
        validation_status=ValidationStatus.VALID,
        reconciliation_status=ReconciliationStatus.CONFIRMED,
    )


def _purchase_order_row(
    row: Mapping[str, str],
    req_ids_by_no: Mapping[str, str],
) -> PurchaseOrderRow:
    requisition_no = _optional(row, "requisition_no")
    return PurchaseOrderRow(
        id=_required(row, "record_id"),
        supplier_id=_optional(row, "supplier_code"),
        requisition_id=None if requisition_no is None else req_ids_by_no.get(requisition_no),
        ordered_on=_optional_date(row, "ordered_on"),
        committed_delivery_date=_optional_date(row, "committed_delivery_date"),
        status=_optional(row, "status"),
        total_amount=_optional_decimal(row, "amount"),
        currency=_optional(row, "currency"),
        validation_status=ValidationStatus.VALID,
        reconciliation_status=ReconciliationStatus.CONFIRMED,
    )


def _delivery_row(
    row: Mapping[str, str],
    po_ids_by_no: Mapping[str, str],
) -> DeliveryRow:
    po_number = _optional(row, "po_number")
    return DeliveryRow(
        id=_required(row, "record_id"),
        purchase_order_id=None if po_number is None else po_ids_by_no.get(po_number),
        delivered_on=_optional_date(row, "delivered_on"),
        validation_status=ValidationStatus.VALID,
        reconciliation_status=ReconciliationStatus.CONFIRMED,
    )


def _document_numbers(
    *,
    requisitions: Sequence[Mapping[str, str]],
    quotes: Sequence[Mapping[str, str]],
    purchase_orders: Sequence[Mapping[str, str]],
    deliveries: Sequence[Mapping[str, str]],
) -> DocumentNumbers:
    origin_source_ids: dict[tuple[str, str], str] = {}
    requisition_numbers: dict[str, str | None] = {}
    needed_by: dict[str, date | None] = {}
    for row in requisitions:
        record_id = _required(row, "record_id")
        requisition_numbers[record_id] = _optional(row, "requisition_no")
        needed_by[record_id] = _optional_date(row, "needed_by")
        origin_source_ids[("requisition", record_id)] = record_id
    quote_numbers: dict[str, str | None] = {}
    for row in quotes:
        record_id = _required(row, "record_id")
        quote_numbers[record_id] = _optional(row, "quote_no")
        origin_source_ids[("quote", record_id)] = record_id
    po_numbers: dict[str, str | None] = {}
    for row in purchase_orders:
        record_id = _required(row, "record_id")
        po_numbers[record_id] = _optional(row, "po_number")
        origin_source_ids[("purchase_order", record_id)] = record_id
    delivery_numbers: dict[str, str | None] = {}
    for row in deliveries:
        record_id = _required(row, "record_id")
        delivery_numbers[record_id] = _optional(row, "delivery_no")
        origin_source_ids[("delivery", record_id)] = record_id
    # Supplier origin ids are required by supplier-scoped helpers if ever
    # touched; evaluation does not otherwise query supplier lineages.
    for row in requisitions:
        supplier_id = _optional(row, "supplier_code")
        if supplier_id is not None:
            origin_source_ids.setdefault(("supplier", supplier_id), supplier_id)
    return DocumentNumbers(
        requisitions=requisition_numbers,
        quotes=quote_numbers,
        purchase_orders=po_numbers,
        deliveries=delivery_numbers,
        needed_by=needed_by,
        origin_source_ids=origin_source_ids,
    )


def _required(row: Mapping[str, str], field: str) -> str:
    value = row.get(field)
    if value is None or not value.strip():
        raise EvaluationDataError(
            "Synthetic evaluation CSV row is missing a required field.",
            code="EVALUATION_DATASET_MALFORMED",
        )
    return value.strip()


def _optional(row: Mapping[str, str], field: str) -> str | None:
    value = row.get(field)
    if value is None or not value.strip():
        return None
    return value.strip()


def _optional_date(row: Mapping[str, str], field: str) -> date | None:
    value = _optional(row, field)
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise EvaluationDataError(
            "Synthetic evaluation CSV row contains an invalid date.",
            code="EVALUATION_DATASET_MALFORMED",
        ) from None


def _optional_decimal(row: Mapping[str, str], field: str) -> Decimal | None:
    value = _optional(row, field)
    if value is None:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        raise EvaluationDataError(
            "Synthetic evaluation CSV row contains an invalid decimal.",
            code="EVALUATION_DATASET_MALFORMED",
        ) from None


__all__ = ["SyntheticDataset", "load_synthetic_dataset"]
