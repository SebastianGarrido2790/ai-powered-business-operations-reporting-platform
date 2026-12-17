"""Worker handler tests for `sourcing.anomaly_detection` (SDD 003)."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.core.persistence.job_store import JobClaim
from app.modules.sourcing.analytics.inputs import CuratedInputs, DocumentNumbers
from app.modules.sourcing.anomaly import (
    AnomalyContractError,
    AnomalyThresholdCatalog,
    ClassificationResult,
    load_anomaly_threshold_catalog,
)
from app.modules.sourcing.anomaly_runtime import handler as handler_module
from app.modules.sourcing.anomaly_runtime.handler import AnomalyDetectionHandler
from app.modules.sourcing.anomaly_runtime.store import SignalRow
from app.modules.sourcing.kpi import (
    DeliveryRow,
    KpiContractError,
    KpiInputsSnapshot,
    PurchaseOrderRow,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
)
from app.modules.sourcing.kpi.types import ReconciliationStatus, ValidationStatus
from app.workers.dispatcher import PermanentJobError, TransientJobError

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIPPED_CATALOG = REPO_ROOT / "config" / "anomaly_thresholds.yaml"
PERIOD = date(2026, 1, 1)
ORIGIN = "erp_master_data"


class _Ids:
    def __init__(self) -> None:
        self._next = 0

    def new(self) -> str:
        self._next += 1
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"anomaly-handler-{self._next}"))


def _supplier(
    supplier_id: str,
    *,
    category: str | None,
) -> SupplierRow:
    return SupplierRow(
        id=supplier_id,
        origin_source_id=ORIGIN,
        origin_external_record_id=f"EXT-{supplier_id[-6:]}",
        name="Supplier",
        country="ES",
        category=category,
        validation_status=ValidationStatus.VALID,
        reconciliation_status=ReconciliationStatus.CONFIRMED,
    )


def _requisition(ids: _Ids, supplier_id: str, requested_on: date) -> str:
    requisition_id = ids.new()
    _REQUISITIONS.append(
        RequisitionRow(
            id=requisition_id,
            supplier_id=supplier_id,
            requested_on=requested_on,
            status="OPEN",
            validation_status=ValidationStatus.VALID,
            reconciliation_status=ReconciliationStatus.CONFIRMED,
        )
    )
    return requisition_id


_REQUISITIONS: list[RequisitionRow] = []


def _price_pair(
    ids: _Ids,
    *,
    supplier_id: str,
    ordered_on: date,
    po_amount: str,
    quotes: list[QuoteRow],
    purchase_orders: list[PurchaseOrderRow],
    origins: dict[tuple[str, str], str],
) -> None:
    requisition_id = _requisition(ids, supplier_id, ordered_on - timedelta(days=1))
    quote_id = ids.new()
    po_id = ids.new()
    quotes.append(
        QuoteRow(
            id=quote_id,
            supplier_id=supplier_id,
            requisition_id=requisition_id,
            quoted_on=None,
            lead_time_days=None,
            amount=Decimal("100.0000"),
            currency="EUR",
            validation_status=ValidationStatus.VALID,
            reconciliation_status=ReconciliationStatus.CONFIRMED,
        )
    )
    purchase_orders.append(
        PurchaseOrderRow(
            id=po_id,
            supplier_id=supplier_id,
            requisition_id=requisition_id,
            ordered_on=ordered_on,
            committed_delivery_date=ordered_on + timedelta(days=10),
            status="OPEN",
            total_amount=Decimal(po_amount),
            currency="EUR",
            validation_status=ValidationStatus.VALID,
            reconciliation_status=ReconciliationStatus.CONFIRMED,
        )
    )
    origins[("purchase_order", po_id)] = ORIGIN


def _lead_pair(
    ids: _Ids,
    *,
    supplier_id: str,
    delivered_on: date,
    delay_days: int,
    purchase_orders: list[PurchaseOrderRow],
    deliveries: list[DeliveryRow],
    origins: dict[tuple[str, str], str],
) -> None:
    po_id = ids.new()
    delivery_id = ids.new()
    purchase_orders.append(
        PurchaseOrderRow(
            id=po_id,
            supplier_id=supplier_id,
            requisition_id=None,
            ordered_on=delivered_on - timedelta(days=10),
            committed_delivery_date=delivered_on - timedelta(days=delay_days),
            status="OPEN",
            total_amount=Decimal("100.0000"),
            currency="EUR",
            validation_status=ValidationStatus.VALID,
            reconciliation_status=ReconciliationStatus.CONFIRMED,
        )
    )
    deliveries.append(
        DeliveryRow(
            id=delivery_id,
            purchase_order_id=po_id,
            delivered_on=delivered_on,
            validation_status=ValidationStatus.VALID,
            reconciliation_status=ReconciliationStatus.CONFIRMED,
        )
    )
    origins[("delivery", delivery_id)] = ORIGIN


def _response_pair(
    ids: _Ids,
    *,
    supplier_id: str,
    quoted_on: date,
    response_days: int,
    quotes: list[QuoteRow],
    origins: dict[tuple[str, str], str],
) -> None:
    requisition_id = _requisition(ids, supplier_id, quoted_on - timedelta(days=response_days))
    quote_id = ids.new()
    quotes.append(
        QuoteRow(
            id=quote_id,
            supplier_id=supplier_id,
            requisition_id=requisition_id,
            quoted_on=quoted_on,
            lead_time_days=None,
            amount=None,
            currency=None,
            validation_status=ValidationStatus.VALID,
            reconciliation_status=ReconciliationStatus.CONFIRMED,
        )
    )
    origins[("quote", quote_id)] = ORIGIN


def _classification_inputs() -> CuratedInputs:
    """Build 2025 baselines plus January 2026 anomaly, normal, and thin rows."""
    _REQUISITIONS.clear()
    ids = _Ids()
    primary = ids.new()
    thin = ids.new()
    quotes: list[QuoteRow] = []
    purchase_orders: list[PurchaseOrderRow] = []
    deliveries: list[DeliveryRow] = []
    origins: dict[tuple[str, str], str] = {}
    baseline_day = date(2025, 6, 1)
    detection_day = date(2026, 1, 15)

    for index in range(20):
        _price_pair(
            ids,
            supplier_id=primary,
            ordered_on=baseline_day,
            po_amount=str(100 + index),
            quotes=quotes,
            purchase_orders=purchase_orders,
            origins=origins,
        )
        _lead_pair(
            ids,
            supplier_id=primary,
            delivered_on=baseline_day,
            delay_days=index % 5,
            purchase_orders=purchase_orders,
            deliveries=deliveries,
            origins=origins,
        )
        _response_pair(
            ids,
            supplier_id=primary,
            quoted_on=baseline_day,
            response_days=(index % 5) + 1,
            quotes=quotes,
            origins=origins,
        )

    _price_pair(
        ids,
        supplier_id=thin,
        ordered_on=baseline_day,
        po_amount="100",
        quotes=quotes,
        purchase_orders=purchase_orders,
        origins=origins,
    )
    _lead_pair(
        ids,
        supplier_id=thin,
        delivered_on=baseline_day,
        delay_days=1,
        purchase_orders=purchase_orders,
        deliveries=deliveries,
        origins=origins,
    )
    _response_pair(
        ids,
        supplier_id=thin,
        quoted_on=baseline_day,
        response_days=2,
        quotes=quotes,
        origins=origins,
    )

    _price_pair(
        ids,
        supplier_id=primary,
        ordered_on=detection_day,
        po_amount="150",
        quotes=quotes,
        purchase_orders=purchase_orders,
        origins=origins,
    )
    _price_pair(
        ids,
        supplier_id=primary,
        ordered_on=detection_day,
        po_amount="110",
        quotes=quotes,
        purchase_orders=purchase_orders,
        origins=origins,
    )
    _price_pair(
        ids,
        supplier_id=thin,
        ordered_on=detection_day,
        po_amount="150",
        quotes=quotes,
        purchase_orders=purchase_orders,
        origins=origins,
    )

    _lead_pair(
        ids,
        supplier_id=primary,
        delivered_on=detection_day,
        delay_days=20,
        purchase_orders=purchase_orders,
        deliveries=deliveries,
        origins=origins,
    )
    _lead_pair(
        ids,
        supplier_id=primary,
        delivered_on=detection_day,
        delay_days=2,
        purchase_orders=purchase_orders,
        deliveries=deliveries,
        origins=origins,
    )
    _lead_pair(
        ids,
        supplier_id=thin,
        delivered_on=detection_day,
        delay_days=2,
        purchase_orders=purchase_orders,
        deliveries=deliveries,
        origins=origins,
    )

    _response_pair(
        ids,
        supplier_id=primary,
        quoted_on=detection_day,
        response_days=20,
        quotes=quotes,
        origins=origins,
    )
    _response_pair(
        ids,
        supplier_id=primary,
        quoted_on=detection_day,
        response_days=3,
        quotes=quotes,
        origins=origins,
    )
    _response_pair(
        ids,
        supplier_id=thin,
        quoted_on=detection_day,
        response_days=3,
        quotes=quotes,
        origins=origins,
    )

    return CuratedInputs(
        snapshot=KpiInputsSnapshot(
            suppliers=[
                _supplier(primary, category="IT"),
                _supplier(thin, category=None),
            ],
            requisitions=list(_REQUISITIONS),
            quotes=quotes,
            purchase_orders=purchase_orders,
            deliveries=deliveries,
        ),
        numbers=DocumentNumbers(
            requisitions={},
            quotes={},
            purchase_orders={},
            deliveries={},
            needed_by={},
            origin_source_ids=origins,
        ),
        quarantined_records=[],
        warning_by_entity={},
        unresolved_by_entity={},
        ambiguous_by_entity={},
    )


def _empty_inputs() -> CuratedInputs:
    return CuratedInputs(
        snapshot=KpiInputsSnapshot(
            suppliers=[],
            requisitions=[],
            quotes=[],
            purchase_orders=[],
            deliveries=[],
        ),
        numbers=DocumentNumbers(
            requisitions={},
            quotes={},
            purchase_orders={},
            deliveries={},
            needed_by={},
            origin_source_ids={},
        ),
        quarantined_records=[],
        warning_by_entity={},
        unresolved_by_entity={},
        ambiguous_by_entity={},
    )


def _claim(
    payload: Mapping[str, Any] | None = None,
    *,
    job_id: uuid.UUID | None = None,
    correlation_id: str | None = "corr-1",
) -> JobClaim:
    resolved_payload: dict[str, Any] = (
        {
            "submitted_by": "analyst-1",
            "detection_period": "2026-01-01",
            "_submission_nonce": "nonce-1",
        }
        if payload is None
        else dict(payload)
    )
    return JobClaim(
        job_id=job_id or uuid.uuid4(),
        job_type="sourcing.anomaly_detection",
        payload=resolved_payload,
        attempt_number=1,
        max_attempts=3,
        correlation_id=correlation_id,
        lease_until=datetime.now(UTC) + timedelta(minutes=5),
    )


class _FakeStore:
    def __init__(
        self,
        *,
        replay: dict[str, Any] | None = None,
        lookup_error: Exception | None = None,
        write_error: Exception | None = None,
    ) -> None:
        self.replay = replay
        self.lookup_error = lookup_error
        self.write_error = write_error
        self.lookup_calls: list[tuple[uuid.UUID, date, str]] = []
        self.write_calls: list[tuple[date, str, tuple[SignalRow, ...]]] = []

    def find_replay_summary(
        self,
        *,
        job_id: uuid.UUID,
        detection_period: date,
        detection_method: str,
    ) -> dict[str, Any] | None:
        self.lookup_calls.append((job_id, detection_period, detection_method))
        if self.lookup_error is not None:
            raise self.lookup_error
        return self.replay

    def replace_snapshot(
        self,
        *,
        detection_period: date,
        detection_method: str,
        rows: Sequence[SignalRow],
    ) -> None:
        if self.write_error is not None:
            raise self.write_error
        self.write_calls.append((detection_period, detection_method, tuple(rows)))


class _RecordingLogger:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def info(self, event: str, **fields: Any) -> None:
        self.events.append((event, fields))


def _handler(
    store: _FakeStore,
    read_inputs: Callable[[], CuratedInputs],
    *,
    catalog_path: Path = SHIPPED_CATALOG,
) -> AnomalyDetectionHandler:
    return AnomalyDetectionHandler(
        store=cast(Any, store),
        read_inputs=read_inputs,
        catalog_path=catalog_path,
    )


def _catalog() -> AnomalyThresholdCatalog:
    return load_anomaly_threshold_catalog(SHIPPED_CATALOG)


def test_handler_persists_all_classifications_for_all_use_cases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    logger = _RecordingLogger()
    monkeypatch.setattr(handler_module, "logger", logger)
    store = _FakeStore()
    job_id = uuid.uuid4()
    handler = _handler(store, _classification_inputs)

    summary = handler(_claim(job_id=job_id, correlation_id="corr-abc"))

    assert summary == {
        "job_id": str(job_id),
        "detection_period": "2026-01-01",
        "detection_method": "deterministic",
        "signal_count": 9,
        "counts": {
            "use_case": {"lead_time": 3, "price_deviation": 3, "response_time": 3},
            "classification": {"ANOMALY": 3, "INSUFFICIENT_DATA": 3, "NORMAL": 3},
            "severity": {"HIGH": 3, "NONE": 6},
        },
    }
    assert store.lookup_calls == [(job_id, PERIOD, "deterministic")]
    assert len(store.write_calls) == 1
    period, method, rows = store.write_calls[0]
    assert (period, method) == (PERIOD, "deterministic")
    assert len(rows) == 9

    by_use_case: dict[str, dict[str, SignalRow]] = {}
    for row in rows:
        by_use_case.setdefault(row.use_case, {})[row.classification] = row
    assert set(by_use_case) == {"price_deviation", "lead_time", "response_time"}
    for use_case, classifications in by_use_case.items():
        assert set(classifications) == {"ANOMALY", "NORMAL", "INSUFFICIENT_DATA"}
        anomalous = classifications["ANOMALY"]
        assert anomalous.severity == "HIGH"
        assert classifications["NORMAL"].severity == "NONE"
        assert classifications["INSUFFICIENT_DATA"].severity == "NONE"
        assert all(row.use_case == use_case for row in classifications.values())

    expected_types = {
        "price_deviation": "purchase_order",
        "lead_time": "delivery",
        "response_time": "quote",
    }
    catalog_version = _catalog().detection_version
    for row in rows:
        assert row.entity_type == expected_types[row.use_case]
        assert isinstance(row.entity_id, uuid.UUID)
        assert isinstance(row.supplier_id, uuid.UUID)
        assert row.detection_period == PERIOD
        assert row.detection_method == "deterministic"
        assert row.detection_version == catalog_version
        assert row.evidence["job_id"] == str(job_id)
        assert row.evidence["correlation_id"] == "corr-abc"
        assert row.evidence["origin_source_id"] == ORIGIN
        assert set(row.evidence) == {
            "job_id",
            "correlation_id",
            "origin_source_id",
            "observed_metric",
            "window_start",
            "window_end",
            "multiplier",
            "minimum_samples",
            "sample_count",
            "supplier_sample_count",
            "category_sample_count",
            "mean",
            "sample_standard_deviation",
            "standardized_deviation",
        }
        assert row.evidence["window_start"] == "2025-01-01"
        assert row.evidence["window_end"] == "2025-12-31"
        assert row.evidence["multiplier"] == "2.5"
        assert row.evidence["minimum_samples"] == 20

    price_anomaly = by_use_case["price_deviation"]["ANOMALY"]
    assert price_anomaly.evidence["observed_metric"] == "0.5"
    assert price_anomaly.evidence["sample_count"] == 20
    assert price_anomaly.evidence["mean"] == "0.095000"
    assert price_anomaly.baseline_value == Decimal("0.0950")
    assert price_anomaly.deviation_value == Decimal("0.4050")
    assert price_anomaly.baseline_basis == "supplier"

    lead_anomaly = by_use_case["lead_time"]["ANOMALY"]
    assert lead_anomaly.evidence["observed_metric"] == "20"
    assert lead_anomaly.baseline_value == Decimal("2.0000")
    response_anomaly = by_use_case["response_time"]["ANOMALY"]
    assert response_anomaly.evidence["observed_metric"] == "20"
    assert response_anomaly.baseline_value == Decimal("3.0000")

    for use_case in ("price_deviation", "lead_time", "response_time"):
        insufficient = by_use_case[use_case]["INSUFFICIENT_DATA"]
        assert insufficient.baseline_value is None
        assert insufficient.deviation_value is None
        assert insufficient.baseline_basis is None
        assert insufficient.evidence["sample_count"] == 0
        assert insufficient.evidence["mean"] is None
        assert insufficient.evidence["supplier_sample_count"] == 1

    assert logger.events == [
        (
            "anomaly_detection",
            {
                "job_id": str(job_id),
                "correlation_id": "corr-abc",
                "detection_period": "2026-01-01",
                "signal_count": 9,
                "counts": {
                    "use_case": {"lead_time": 3, "price_deviation": 3, "response_time": 3},
                    "classification": {"ANOMALY": 3, "INSUFFICIENT_DATA": 3, "NORMAL": 3},
                    "severity": {"HIGH": 3, "NONE": 6},
                },
                "outcome": "succeeded",
            },
        )
    ]


def test_zero_result_month_succeeds_with_an_empty_snapshot() -> None:
    store = _FakeStore()
    handler = _handler(store, _empty_inputs)
    job_id = uuid.uuid4()

    summary = handler(_claim(job_id=job_id))

    assert summary["signal_count"] == 0
    assert summary["counts"] == {
        "use_case": {},
        "classification": {},
        "severity": {},
    }
    assert store.write_calls == [(PERIOD, "deterministic", ())]


def test_replay_returns_recorded_summary_without_rewriting() -> None:
    recorded = {
        "job_id": str(uuid.uuid4()),
        "detection_period": "2026-01-01",
        "detection_method": "deterministic",
        "signal_count": 3,
        "counts": {
            "use_case": {"price_deviation": 3},
            "classification": {"ANOMALY": 3},
            "severity": {"HIGH": 3},
        },
    }
    store = _FakeStore(replay=recorded)
    read_calls: list[int] = []

    def forbidden_read() -> CuratedInputs:
        read_calls.append(1)
        raise AssertionError("replayed jobs must not read curated inputs")

    handler = _handler(store, forbidden_read)

    result = handler(_claim())

    assert result == recorded
    assert read_calls == []
    assert store.write_calls == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"submitted_by": "", "detection_period": "2026-01-01"},
        {"submitted_by": "   ", "detection_period": "2026-01-01"},
        {"submitted_by": 42, "detection_period": "2026-01-01"},
        {"submitted_by": "analyst-1"},
        {"submitted_by": "analyst-1", "detection_period": "2026-1"},
        {"submitted_by": "analyst-1", "detection_period": "2026-01"},
        {"submitted_by": "analyst-1", "detection_period": "2026-01-02"},
        {"submitted_by": "analyst-1", "detection_period": "2026-13-01"},
        {"submitted_by": "analyst-1", "detection_period": 20260101},
    ],
)
def test_malformed_payload_is_a_permanent_job_invalid_error(
    payload: Mapping[str, Any],
) -> None:
    store = _FakeStore()
    handler = _handler(store, _empty_inputs)

    with pytest.raises(PermanentJobError, match="ANOMALY_JOB_INVALID"):
        handler(_claim(payload))

    assert store.lookup_calls == []
    assert store.write_calls == []


def test_invalid_catalog_is_a_permanent_config_error(tmp_path: Path) -> None:
    store = _FakeStore()
    handler = _handler(store, _empty_inputs, catalog_path=tmp_path / "missing.yaml")

    with pytest.raises(PermanentJobError, match="ANOMALY_CONFIG_INVALID") as excinfo:
        handler(_claim())

    assert str(tmp_path) not in str(excinfo.value)
    assert store.write_calls == []


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("ANOMALY_USE_CASE_UNSUPPORTED", "ANOMALY_JOB_INVALID"),
        ("ANOMALY_OBSERVATION_INVALID", "ANOMALY_CONTRACT_INVALID"),
    ],
)
def test_engine_contract_errors_map_to_sanitized_permanent_errors(
    monkeypatch: pytest.MonkeyPatch,
    code: str,
    expected: str,
) -> None:
    def broken_classify(*args: Any, **kwargs: Any) -> tuple[ClassificationResult, ...]:
        raise AnomalyContractError(code, "sensitive engine details")

    monkeypatch.setattr(handler_module, "classify", broken_classify)
    store = _FakeStore()
    handler = _handler(store, _empty_inputs)

    with pytest.raises(PermanentJobError, match=expected) as excinfo:
        handler(_claim())

    assert "sensitive engine details" not in str(excinfo.value)
    assert store.write_calls == []


def test_kpi_contract_error_is_a_permanent_contract_error() -> None:
    def broken_read() -> CuratedInputs:
        raise KpiContractError("KPI_INPUT_INVALID", "sensitive input details")

    store = _FakeStore()
    handler = _handler(store, broken_read)

    with pytest.raises(PermanentJobError, match="ANOMALY_CONTRACT_INVALID") as excinfo:
        handler(_claim())

    assert "sensitive input details" not in str(excinfo.value)
    assert store.write_calls == []


@pytest.mark.parametrize("failure_source", ["lookup", "read", "write"])
def test_sqlalchemy_failure_is_a_transient_database_error(
    failure_source: str,
) -> None:
    error = SQLAlchemyError("connection lost")
    store = _FakeStore(
        lookup_error=error if failure_source == "lookup" else None,
        write_error=error if failure_source == "write" else None,
    )

    def read_inputs() -> CuratedInputs:
        if failure_source == "read":
            raise error
        return _empty_inputs()

    handler = _handler(store, read_inputs)

    with pytest.raises(TransientJobError, match="ANOMALY_DATABASE_ERROR") as excinfo:
        handler(_claim())

    assert "connection lost" not in str(excinfo.value)
    assert store.write_calls == []


@pytest.mark.parametrize("failure_source", ["lookup", "read", "write"])
def test_unexpected_failure_is_a_permanent_internal_error(
    failure_source: str,
) -> None:
    error = RuntimeError("unexpected internal detail")
    store = _FakeStore(
        lookup_error=error if failure_source == "lookup" else None,
        write_error=error if failure_source == "write" else None,
    )

    def read_inputs() -> CuratedInputs:
        if failure_source == "read":
            raise error
        return _empty_inputs()

    handler = _handler(store, read_inputs)

    with pytest.raises(PermanentJobError, match="ANOMALY_INTERNAL_ERROR") as excinfo:
        handler(_claim())

    assert "unexpected internal detail" not in str(excinfo.value)
    assert store.write_calls == []
