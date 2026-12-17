"""PostgreSQL tests for atomic anomaly-signal snapshot replacement.

Governed by:
- SDD 003 FR-AP-03, FR-AP-04, FR-AP-11, FR-AP-13..16; plan 1.4.
- AC-02, AC-06, AC-08..AC-10: natural-key upsert preserving identity,
  stale and zero-result deletion, method coexistence, rollback, serialization,
  and replay summary lookup.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError

from app.modules.sourcing.anomaly_runtime.store import (
    AnomalyStoreError,
    PostgresAnomalyStore,
    SignalRow,
    advisory_lock_key,
    build_summary,
    summarize_rows,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ALEMBIC_INI = PROJECT_ROOT / "alembic.ini"
MIGRATIONS_DIR = PROJECT_ROOT / "database" / "migrations"

requires_database = pytest.mark.skipif(
    not os.environ.get("BOPF_TEST_DATABASE_URL"),
    reason="Set BOPF_TEST_DATABASE_URL to run PostgreSQL integration checks.",
)
pytestmark = requires_database

PERIOD = date(2026, 1, 1)
OTHER_PERIOD = date(2026, 2, 1)
METHOD = "deterministic"


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    url = os.environ["BOPF_TEST_DATABASE_URL"]
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")
    database_engine = create_engine(url)
    try:
        yield database_engine
    finally:
        database_engine.dispose()


@pytest.fixture(autouse=True)
def clean_signals(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM sourcing.anomaly_signals"))


def _row(
    *,
    entity_id: uuid.UUID | None = None,
    supplier_id: uuid.UUID | None = None,
    use_case: str = "price_deviation",
    entity_type: str = "purchase_order",
    detection_period: date = PERIOD,
    classification: str = "ANOMALY",
    severity: str = "HIGH",
    deviation_value: Decimal | None = Decimal("1.2000"),
    baseline_value: Decimal | None = Decimal("0.2000"),
    baseline_basis: str | None = "supplier",
    detection_method: str = METHOD,
    detection_version: str = "1.0.0+1.0.0+abcdef123456",
    evidence: dict[str, Any] | None = None,
) -> SignalRow:
    return SignalRow(
        use_case=use_case,
        entity_type=entity_type,
        entity_id=entity_id or uuid.uuid4(),
        supplier_id=supplier_id or uuid.uuid4(),
        detection_period=detection_period,
        classification=classification,
        severity=severity,
        deviation_value=deviation_value,
        baseline_value=baseline_value,
        baseline_basis=baseline_basis,
        detection_method=detection_method,
        detection_version=detection_version,
        evidence=({"origin_source_id": "erp_master_data"} if evidence is None else dict(evidence)),
    )


def _query(engine: Engine, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
    with engine.connect() as connection:
        return list(connection.execute(text(sql), params or {}).all())


def _entity_types(engine: Engine) -> list[tuple[Any, ...]]:
    return [
        tuple(row)
        for row in _query(
            engine,
            "SELECT use_case, entity_type, entity_id, detection_method, classification, "
            "severity, suppressed, evidence FROM sourcing.anomaly_signals",
        )
    ]


def test_replacement_persists_complete_rows_with_defaults(engine: Engine) -> None:
    store = PostgresAnomalyStore(engine)
    supplier = uuid.uuid4()
    rows = [
        _row(
            supplier_id=supplier,
            classification="ANOMALY",
            severity="HIGH",
            evidence={"job_id": str(uuid.uuid4()), "origin_source_id": "erp_master_data"},
        ),
        _row(
            supplier_id=supplier,
            use_case="lead_time",
            entity_type="delivery",
            classification="NORMAL",
            severity="NONE",
            deviation_value=Decimal("0.2500"),
            baseline_value=Decimal("2.0000"),
            baseline_basis="supplier",
            evidence={"job_id": str(uuid.uuid4()), "origin_source_id": "erp_master_data"},
        ),
        _row(
            supplier_id=supplier,
            use_case="response_time",
            entity_type="quote",
            classification="INSUFFICIENT_DATA",
            severity="NONE",
            deviation_value=None,
            baseline_value=None,
            baseline_basis=None,
            evidence={"job_id": str(uuid.uuid4()), "origin_source_id": "erp_master_data"},
        ),
    ]

    store.replace_snapshot(detection_period=PERIOD, detection_method=METHOD, rows=rows)

    assert store.count_signals() == 3
    saved = _query(
        engine,
        "SELECT signal_id, use_case, entity_type, entity_id, supplier_id, detection_period, "
        "detected_at, classification, severity, deviation_value, baseline_value, "
        "baseline_basis, detection_method, detection_version, evidence, suppressed "
        "FROM sourcing.anomaly_signals ORDER BY use_case",
    )
    assert len(saved) == 3
    for db_row, expected in zip(saved, sorted(rows, key=lambda item: item.use_case), strict=True):
        signal_id, use_case, entity_type, entity_id, supplier_id, period, detected_at, *rest = (
            db_row
        )
        assert isinstance(signal_id, uuid.UUID)
        assert use_case == expected.use_case
        assert entity_type == expected.entity_type
        assert entity_id == expected.entity_id
        assert supplier_id == expected.supplier_id
        assert period == PERIOD
        assert isinstance(detected_at, datetime)
        assert detected_at.tzinfo is not None
        (
            classification,
            severity,
            deviation,
            baseline,
            basis,
            method,
            version,
            evidence,
            suppressed,
        ) = rest
        assert classification == expected.classification
        assert severity == expected.severity
        assert deviation == expected.deviation_value
        assert baseline == expected.baseline_value
        assert basis == expected.baseline_basis
        assert method == expected.detection_method
        assert version == expected.detection_version
        assert evidence == expected.evidence
        assert suppressed is False


def test_natural_key_upsert_preserves_signal_id_suppressed_and_updates_fields(
    engine: Engine,
) -> None:
    store = PostgresAnomalyStore(engine)
    entity_id = uuid.uuid4()
    supplier_id = uuid.uuid4()
    original = _row(
        entity_id=entity_id,
        supplier_id=supplier_id,
        evidence={"job_id": str(uuid.uuid4()), "origin_source_id": "erp_master_data"},
    )
    store.replace_snapshot(detection_period=PERIOD, detection_method=METHOD, rows=[original])
    saved = _query(
        engine,
        "SELECT signal_id FROM sourcing.anomaly_signals",
    )
    original_id = saved[0][0]
    with engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE sourcing.anomaly_signals SET suppressed = true, "
                "detected_at = '2000-01-01T00:00:00+00:00'"
            )
        )

    updated = _row(
        entity_id=entity_id,
        supplier_id=supplier_id,
        classification="NORMAL",
        severity="NONE",
        deviation_value=None,
        baseline_value=None,
        baseline_basis=None,
        detection_version="1.0.0+1.0.0+fedcba654321",
        evidence={"job_id": str(uuid.uuid4()), "origin_source_id": "erp_master_data"},
    )
    store.replace_snapshot(detection_period=PERIOD, detection_method=METHOD, rows=[updated])

    assert store.count_signals() == 1
    row = _query(
        engine,
        "SELECT signal_id, classification, severity, deviation_value, baseline_value, "
        "baseline_basis, detection_version, evidence, detected_at, suppressed "
        "FROM sourcing.anomaly_signals",
    )[0]
    assert row[0] == original_id
    assert row[1] == "NORMAL"
    assert row[2] == "NONE"
    assert row[3] is None
    assert row[4] is None
    assert row[5] is None
    assert row[6] == "1.0.0+1.0.0+fedcba654321"
    assert row[7] == updated.evidence
    assert row[8] > datetime(2000, 1, 1, tzinfo=UTC)
    assert row[9] is True


def test_replacement_deletes_only_stale_rows_for_period_and_method(engine: Engine) -> None:
    store = PostgresAnomalyStore(engine)
    supplier_id = uuid.uuid4()
    kept_entity = uuid.uuid4()
    stale_entity = uuid.uuid4()
    other_period_entity = uuid.uuid4()
    other_method_entity = uuid.uuid4()

    store.replace_snapshot(
        detection_period=PERIOD,
        detection_method=METHOD,
        rows=[
            _row(entity_id=kept_entity, supplier_id=supplier_id),
            _row(entity_id=stale_entity, supplier_id=supplier_id),
        ],
    )
    store.replace_snapshot(
        detection_period=OTHER_PERIOD,
        detection_method=METHOD,
        rows=[
            _row(
                entity_id=other_period_entity,
                supplier_id=supplier_id,
                detection_period=OTHER_PERIOD,
            )
        ],
    )
    store.replace_snapshot(
        detection_period=PERIOD,
        detection_method="alternate",
        rows=[
            _row(
                entity_id=other_method_entity,
                supplier_id=supplier_id,
                detection_method="alternate",
            )
        ],
    )

    store.replace_snapshot(
        detection_period=PERIOD,
        detection_method=METHOD,
        rows=[
            _row(
                entity_id=kept_entity,
                supplier_id=supplier_id,
                classification="NORMAL",
                severity="NONE",
            )
        ],
    )

    rows = _entity_types(engine)
    assert len(rows) == 3
    by_key = {
        (period, method, str(entity_id)): (classification, severity)
        for (
            _use_case,
            _entity_type,
            entity_id,
            method,
            classification,
            severity,
            _suppressed,
            _evidence,
        ) in rows
        for period in [PERIOD if entity_id != other_period_entity else OTHER_PERIOD]
    }
    assert by_key[(PERIOD, METHOD, str(kept_entity))] == ("NORMAL", "NONE")
    assert (PERIOD, METHOD, str(stale_entity)) not in by_key
    assert by_key[(OTHER_PERIOD, METHOD, str(other_period_entity))] == ("ANOMALY", "HIGH")
    assert by_key[(PERIOD, "alternate", str(other_method_entity))] == ("ANOMALY", "HIGH")


def test_zero_result_replacement_removes_all_rows_for_period_and_method(engine: Engine) -> None:
    store = PostgresAnomalyStore(engine)
    supplier_id = uuid.uuid4()
    store.replace_snapshot(
        detection_period=PERIOD,
        detection_method=METHOD,
        rows=[
            _row(supplier_id=supplier_id),
            _row(
                supplier_id=supplier_id,
                use_case="lead_time",
                entity_type="delivery",
            ),
        ],
    )
    store.replace_snapshot(
        detection_period=PERIOD,
        detection_method="alternate",
        rows=[_row(supplier_id=supplier_id, detection_method="alternate")],
    )
    store.replace_snapshot(
        detection_period=OTHER_PERIOD,
        detection_method=METHOD,
        rows=[_row(supplier_id=supplier_id, detection_period=OTHER_PERIOD)],
    )

    store.replace_snapshot(detection_period=PERIOD, detection_method=METHOD, rows=[])

    remaining = _entity_types(engine)
    assert len(remaining) == 2
    assert {row[3] for row in remaining} == {METHOD, "alternate"}
    assert any(row[0] == "price_deviation" and row[3] == METHOD for row in remaining)


def test_database_failure_rolls_back_all_writes_leaving_prior_snapshot(engine: Engine) -> None:
    store = PostgresAnomalyStore(engine)
    entity_id = uuid.uuid4()
    supplier_id = uuid.uuid4()
    original = _row(
        entity_id=entity_id,
        supplier_id=supplier_id,
        evidence={"job_id": "old-job", "origin_source_id": "erp_master_data"},
    )
    store.replace_snapshot(detection_period=PERIOD, detection_method=METHOD, rows=[original])

    changed = _row(
        entity_id=entity_id,
        supplier_id=supplier_id,
        classification="NORMAL",
        severity="NONE",
        evidence={"job_id": "new-job", "origin_source_id": "erp_master_data"},
    )
    invalid = _row(classification="BOGUS", severity="NONE")

    with pytest.raises(IntegrityError):
        store.replace_snapshot(
            detection_period=PERIOD,
            detection_method=METHOD,
            rows=[changed, invalid],
        )

    saved = _entity_types(engine)
    assert len(saved) == 1
    assert saved[0][4] == "ANOMALY"
    assert saved[0][5] == "HIGH"
    assert saved[0][7] == {"job_id": "old-job", "origin_source_id": "erp_master_data"}


@pytest.mark.parametrize(
    ("period", "method"),
    [
        (date(2026, 1, 2), METHOD),
        (PERIOD, "   "),
    ],
)
def test_invalid_period_or_method_is_rejected_before_writing(
    engine: Engine, period: date, method: str
) -> None:
    store = PostgresAnomalyStore(engine)
    with pytest.raises(AnomalyStoreError):
        store.replace_snapshot(detection_period=period, detection_method=method, rows=[])
    assert store.count_signals() == 0


def test_invalid_row_sets_are_rejected_before_writing(engine: Engine) -> None:
    store = PostgresAnomalyStore(engine)
    row = _row()
    bad_cases = [
        [row, row],
        [_row(detection_period=OTHER_PERIOD)],
        [_row(detection_method="other")],
        [replace(row, evidence=["not", "an", "object"])],  # type: ignore[arg-type]
    ]
    for rows in bad_cases:
        with pytest.raises(AnomalyStoreError):
            store.replace_snapshot(
                detection_period=PERIOD,
                detection_method=METHOD,
                rows=rows,
            )
    assert store.count_signals() == 0


def test_replay_summary_matches_only_recorded_period_method_and_job(engine: Engine) -> None:
    store = PostgresAnomalyStore(engine)
    job_id = uuid.uuid4()
    other_job = uuid.uuid4()
    rows = [
        _row(use_case="price_deviation", evidence={"job_id": str(job_id)}),
        _row(
            use_case="lead_time",
            entity_type="delivery",
            classification="NORMAL",
            severity="NONE",
            evidence={"job_id": str(job_id)},
        ),
        _row(
            use_case="response_time",
            entity_type="quote",
            classification="NORMAL",
            severity="NONE",
            evidence={"job_id": str(other_job)},
        ),
    ]
    store.replace_snapshot(detection_period=PERIOD, detection_method=METHOD, rows=rows)

    summary = store.find_replay_summary(
        job_id=job_id, detection_period=PERIOD, detection_method=METHOD
    )
    assert summary == build_summary(
        job_id=job_id,
        detection_period=PERIOD,
        detection_method=METHOD,
        use_cases=["price_deviation", "lead_time"],
        classifications=["ANOMALY", "NORMAL"],
        severities=["HIGH", "NONE"],
    )
    assert summary is not None
    assert summary["signal_count"] == 2
    assert summary["counts"] == {
        "use_case": {"lead_time": 1, "price_deviation": 1},
        "classification": {"ANOMALY": 1, "NORMAL": 1},
        "severity": {"HIGH": 1, "NONE": 1},
    }

    assert (
        store.find_replay_summary(
            job_id=other_job, detection_period=PERIOD, detection_method=METHOD
        )
        is not None
    )
    assert (
        store.find_replay_summary(
            job_id=uuid.uuid4(), detection_period=PERIOD, detection_method=METHOD
        )
        is None
    )
    assert (
        store.find_replay_summary(
            job_id=job_id, detection_period=OTHER_PERIOD, detection_method=METHOD
        )
        is None
    )
    assert (
        store.find_replay_summary(
            job_id=job_id, detection_period=PERIOD, detection_method="alternate"
        )
        is None
    )


def test_summarize_rows_uses_the_recorded_summary_shape() -> None:
    job_id = uuid.uuid4()
    rows = [
        _row(use_case="price_deviation", classification="ANOMALY", severity="HIGH"),
        _row(use_case="lead_time", classification="NORMAL", severity="NONE"),
    ]
    assert summarize_rows(
        rows, job_id=job_id, detection_period=PERIOD, detection_method=METHOD
    ) == build_summary(
        job_id=job_id,
        detection_period=PERIOD,
        detection_method=METHOD,
        use_cases=["price_deviation", "lead_time"],
        classifications=["ANOMALY", "NORMAL"],
        severities=["HIGH", "NONE"],
    )


def test_advisory_lock_serializes_same_period_and_method_only(engine: Engine) -> None:
    store = PostgresAnomalyStore(engine)
    assert advisory_lock_key(PERIOD, METHOD) != advisory_lock_key(PERIOD, "alternate")
    assert advisory_lock_key(PERIOD, METHOD) != advisory_lock_key(OTHER_PERIOD, METHOD)

    holder = engine.connect()
    transaction = holder.begin()
    try:
        holder.execute(
            text("SELECT pg_advisory_xact_lock(:key)"),
            {"key": advisory_lock_key(PERIOD, METHOD)},
        )
        started = threading.Event()

        def blocked_write() -> None:
            started.set()
            store.replace_snapshot(
                detection_period=PERIOD,
                detection_method=METHOD,
                rows=[_row()],
            )

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(blocked_write)
            assert started.wait(timeout=5)
            time.sleep(0.2)
            assert not future.done()

            store.replace_snapshot(
                detection_period=OTHER_PERIOD,
                detection_method=METHOD,
                rows=[_row(detection_period=OTHER_PERIOD)],
            )
            store.replace_snapshot(
                detection_period=PERIOD,
                detection_method="alternate",
                rows=[_row(detection_method="alternate")],
            )
            assert store.count_signals() == 2

            transaction.rollback()
            future.result(timeout=10)
        assert store.count_signals() == 3
    finally:
        if transaction.is_active:
            transaction.rollback()
        holder.close()


def test_lock_key_is_deterministic_and_fits_signed_bigint() -> None:
    key = advisory_lock_key(PERIOD, METHOD)
    assert key == advisory_lock_key(PERIOD, METHOD)
    assert -(2**63) <= key < 2**63


def test_failed_replace_does_not_delete_prior_rows_when_validation_fails(engine: Engine) -> None:
    store = PostgresAnomalyStore(engine)
    store.replace_snapshot(
        detection_period=PERIOD,
        detection_method=METHOD,
        rows=[_row()],
    )
    with pytest.raises(AnomalyStoreError):
        store.replace_snapshot(
            detection_period=PERIOD,
            detection_method=METHOD,
            rows=[_row(detection_period=OTHER_PERIOD)],
        )
    assert store.count_signals() == 1


def test_time_fields_are_recorded_in_utc_aware_form(engine: Engine) -> None:
    store = PostgresAnomalyStore(engine)
    store.replace_snapshot(detection_period=PERIOD, detection_method=METHOD, rows=[_row()])
    detected = _query(
        engine, "SELECT detected_at, detected_at AT TIME ZONE 'UTC' FROM sourcing.anomaly_signals"
    )[0]
    assert isinstance(detected[0], datetime)
    assert detected[0].tzinfo is not None
    assert abs(detected[0] - datetime.now(UTC)) < timedelta(minutes=5)
