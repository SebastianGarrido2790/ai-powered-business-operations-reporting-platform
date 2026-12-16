"""Deterministic baseline engine tests for SDD 002 (AC-01..AC-11)."""

from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import yaml  # type: ignore[import-untyped]

from app.modules.sourcing.anomaly import (
    AnomalyContractError,
    AnomalyThresholdCatalog,
    BaselineBasis,
    BaselineStats,
    Classification,
    LeadTimeObservation,
    PriceObservation,
    ResponseTimeObservation,
    Severity,
    UseCase,
    classify,
    classify_value,
    load_anomaly_threshold_catalog,
    resolve_baseline,
    trailing_window,
)
from app.modules.sourcing.anomaly.baseline import detection_month_bounds
from app.modules.sourcing.anomaly.types import ENTITY_TYPE_BY_USE_CASE

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIPPED_CATALOG = REPO_ROOT / "config" / "anomaly_thresholds.yaml"


def _catalog_file(
    tmp_path: Path,
    *,
    filename: str = "thresholds.yaml",
    multiplier: str = "2.5",
    minimum_samples: int = 3,
) -> Path:
    entries = [
        {
            "use_case": use_case,
            "multiplier": multiplier,
            "minimum_samples": minimum_samples,
            "fallback": "category_then_insufficient",
        }
        for use_case in ("price_deviation", "lead_time", "response_time")
    ]
    payload = {
        "version": 1,
        "catalog_version": "1.0.0",
        "thresholds": entries,
    }
    path = tmp_path / filename
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    return path


def _catalog(
    tmp_path: Path,
    *,
    filename: str = "thresholds.yaml",
    multiplier: str = "2.5",
    minimum_samples: int = 3,
) -> AnomalyThresholdCatalog:
    return load_anomaly_threshold_catalog(
        _catalog_file(
            tmp_path,
            filename=filename,
            multiplier=multiplier,
            minimum_samples=minimum_samples,
        )
    )


def _lead(
    entity_id: str,
    *,
    days: int,
    delivered_on: date,
    supplier: str = "SUP-1",
    category: str | None = "CAT-A",
) -> LeadTimeObservation:
    return LeadTimeObservation(
        entity_id=entity_id,
        supplier_id=supplier,
        category=category,
        committed_date=delivered_on - timedelta(days=days),
        delivered_on=delivered_on,
    )


def _quote(
    entity_id: str,
    *,
    days: int,
    quoted_on: date,
    supplier: str = "SUP-1",
    category: str | None = "CAT-A",
) -> ResponseTimeObservation:
    return ResponseTimeObservation(
        entity_id=entity_id,
        supplier_id=supplier,
        category=category,
        requested_on=quoted_on - timedelta(days=days),
        quoted_on=quoted_on,
    )


def _price(
    entity_id: str,
    *,
    po_amount: str,
    quote_amount: str = "1",
    ordered_on: date,
    supplier: str = "SUP-1",
    category: str | None = "CAT-A",
    po_currency: str | None = "USD",
    quote_currency: str | None = "USD",
) -> PriceObservation:
    return PriceObservation(
        entity_id=entity_id,
        supplier_id=supplier,
        category=category,
        ordered_on=ordered_on,
        po_amount=Decimal(po_amount),
        quote_amount=Decimal(quote_amount),
        po_currency=po_currency,
        quote_currency=quote_currency,
    )


def _history_dates(count: int) -> list[date]:
    start = date(2026, 1, 1)
    return [start + timedelta(days=offset) for offset in range(count)]


# ----------------------------------------------------------------------
# Baseline window and resolution
# ----------------------------------------------------------------------
def test_trailing_window_covers_twelve_calendar_months_before_detection() -> None:
    june = trailing_window(date(2026, 6, 1))
    assert (june.start, june.end) == (date(2025, 6, 1), date(2026, 5, 31))

    january = trailing_window(date(2026, 1, 1))
    assert (january.start, january.end) == (date(2025, 1, 1), date(2025, 12, 31))

    leap_march = trailing_window(date(2024, 3, 1))
    assert (leap_march.start, leap_march.end) == (date(2023, 3, 1), date(2024, 2, 29))

    february = trailing_window(date(2025, 2, 1))
    assert (february.start, february.end) == (date(2024, 2, 1), date(2025, 1, 31))

    assert detection_month_bounds(date(2026, 12, 1)) == (
        date(2026, 12, 1),
        date(2026, 12, 31),
    )
    assert june.contains(date(2025, 6, 1))
    assert june.contains(date(2026, 5, 31))
    assert not june.contains(date(2025, 5, 31))
    assert not june.contains(date(2026, 6, 1))


def test_engine_window_boundaries_and_detection_month_exclusion(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _lead("OLD-1", days=0, delivered_on=date(2025, 5, 31)),
        _lead("IN-1", days=0, delivered_on=date(2025, 6, 1)),
        _lead("IN-2", days=3, delivered_on=date(2026, 5, 31)),
        _lead("JUN-1", days=10, delivered_on=date(2026, 6, 15)),
        _lead("JUL-1", days=10, delivered_on=date(2026, 7, 1)),
    ]

    results = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)

    assert [result.entity_id for result in results] == ["JUN-1"]
    result = results[0]
    assert result.classification is Classification.INSUFFICIENT_DATA
    assert result.evidence.supplier_sample_count == 2
    assert result.evidence.category_sample_count == 2

    observations.append(_lead("IN-3", days=6, delivered_on=date(2026, 1, 10)))
    resolved = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)
    assert resolved[0].baseline_basis is BaselineBasis.SUPPLIER
    assert resolved[0].baseline_sample_count == 3


def test_supplier_baseline_is_preferred_when_threshold_is_met(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _lead("H-1", days=0, delivered_on=date(2026, 1, 1)),
        _lead("H-2", days=3, delivered_on=date(2026, 1, 2)),
        _lead("H-3", days=6, delivered_on=date(2026, 1, 3)),
        _lead("O-1", days=100, delivered_on=date(2026, 1, 4), supplier="SUP-2"),
        _lead("O-2", days=100, delivered_on=date(2026, 1, 5), supplier="SUP-2"),
        _lead("O-3", days=100, delivered_on=date(2026, 1, 6), supplier="SUP-2"),
        _lead("C-1", days=20, delivered_on=date(2026, 6, 10)),
    ]

    result = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)[0]

    assert result.baseline_basis is BaselineBasis.SUPPLIER
    assert result.baseline_sample_count == 3
    assert result.evidence.supplier_sample_count == 3
    assert result.evidence.category_sample_count == 6
    assert result.baseline_value == Decimal("3.000000")
    assert result.evidence.mean == Decimal("3.000000")
    assert result.evidence.sample_standard_deviation == Decimal("3.000000")


def test_thin_supplier_falls_back_to_category_baseline(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _lead("H-1", days=0, delivered_on=date(2026, 1, 1)),
        _lead("H-2", days=3, delivered_on=date(2026, 1, 2)),
        _lead("H-3", days=6, delivered_on=date(2026, 1, 3)),
        _lead("T-1", days=9, delivered_on=date(2026, 1, 4), supplier="SUP-2"),
        _lead("T-2", days=12, delivered_on=date(2026, 1, 5), supplier="SUP-2"),
        _lead("C-1", days=7, delivered_on=date(2026, 6, 10), supplier="SUP-2"),
    ]

    result = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)[0]

    assert result.baseline_basis is BaselineBasis.CATEGORY
    assert result.evidence.supplier_sample_count == 2
    assert result.evidence.category_sample_count == 5
    assert result.baseline_sample_count == 5
    assert result.baseline_value == Decimal("6.000000")


def test_both_populations_below_minimum_abstain(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _lead("H-1", days=0, delivered_on=date(2026, 1, 1), category="CAT-B"),
        _lead("H-2", days=3, delivered_on=date(2026, 1, 2), category="CAT-B"),
        _lead("C-1", days=7, delivered_on=date(2026, 6, 10), category="CAT-B"),
    ]

    result = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)[0]

    assert result.classification is Classification.INSUFFICIENT_DATA
    assert result.severity is Severity.NONE
    assert result.baseline_basis is None
    assert result.baseline_value is None
    assert result.deviation_value is None
    assert result.baseline_sample_count == 0
    assert result.evidence.supplier_sample_count == 2
    assert result.evidence.category_sample_count == 2
    assert result.evidence.mean is None
    assert result.evidence.sample_standard_deviation is None
    assert result.evidence.standardized_deviation is None


def test_missing_category_prevents_category_fallback(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _lead("H-1", days=0, delivered_on=date(2026, 1, 1)),
        _lead("H-2", days=3, delivered_on=date(2026, 1, 2)),
        _lead("H-3", days=6, delivered_on=date(2026, 1, 3)),
        _lead("T-1", days=2, delivered_on=date(2026, 1, 4), supplier="SUP-2", category=None),
        _lead("T-2", days=4, delivered_on=date(2026, 1, 5), supplier="SUP-2", category=None),
        _lead("C-1", days=7, delivered_on=date(2026, 6, 10), supplier="SUP-2", category=None),
    ]

    result = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)[0]

    assert result.classification is Classification.INSUFFICIENT_DATA
    assert result.evidence.supplier_sample_count == 2
    assert result.evidence.category_sample_count == 0


def test_resolve_baseline_statistics_use_sample_standard_deviation() -> None:
    resolution = resolve_baseline(
        supplier_values=[Decimal("0"), Decimal("3"), Decimal("6")],
        category_values=[],
        minimum_samples=3,
    )

    assert resolution.basis is BaselineBasis.SUPPLIER
    assert resolution.stats is not None
    assert resolution.stats.mean == Decimal("3")
    assert resolution.stats.sample_standard_deviation == Decimal("3")


# ----------------------------------------------------------------------
# Thresholds, direction, severity, and zero-SD rules
# ----------------------------------------------------------------------
def _stats(sd: str = "1", mean: str = "0") -> BaselineStats:
    return BaselineStats(
        mean=Decimal(mean),
        sample_standard_deviation=Decimal(sd),
        sample_count=20,
    )


@pytest.mark.parametrize(
    ("z", "expected_classification", "expected_severity"),
    [
        ("2.5", Classification.NORMAL, Severity.NONE),
        ("2.500001", Classification.ANOMALY, Severity.LOW),
        ("-2.5", Classification.NORMAL, Severity.NONE),
        ("-2.500001", Classification.ANOMALY, Severity.LOW),
        ("3.75", Classification.ANOMALY, Severity.LOW),
        ("3.750001", Classification.ANOMALY, Severity.MEDIUM),
        ("5", Classification.ANOMALY, Severity.MEDIUM),
        ("5.000001", Classification.ANOMALY, Severity.HIGH),
        ("-5.000001", Classification.ANOMALY, Severity.HIGH),
    ],
)
def test_price_deviation_is_two_sided_with_exact_bands(
    z: str,
    expected_classification: Classification,
    expected_severity: Severity,
) -> None:
    outcome = classify_value(
        use_case=UseCase.PRICE_DEVIATION,
        value=Decimal(z),
        stats=_stats(),
        multiplier=Decimal("2.5"),
    )

    assert outcome.classification is expected_classification
    assert outcome.severity is expected_severity
    assert outcome.standardized_deviation == Decimal(z)


@pytest.mark.parametrize("use_case", [UseCase.LEAD_TIME, UseCase.RESPONSE_TIME])
@pytest.mark.parametrize(
    ("z", "expected_classification", "expected_severity"),
    [
        ("2.5", Classification.NORMAL, Severity.NONE),
        ("2.500001", Classification.ANOMALY, Severity.LOW),
        ("3.75", Classification.ANOMALY, Severity.LOW),
        ("3.750001", Classification.ANOMALY, Severity.MEDIUM),
        ("5", Classification.ANOMALY, Severity.MEDIUM),
        ("5.000001", Classification.ANOMALY, Severity.HIGH),
        ("-2.500001", Classification.NORMAL, Severity.NONE),
        ("-100", Classification.NORMAL, Severity.NONE),
    ],
)
def test_lead_and_response_are_upper_tail_only_with_exact_bands(
    use_case: UseCase,
    z: str,
    expected_classification: Classification,
    expected_severity: Severity,
) -> None:
    outcome = classify_value(
        use_case=use_case,
        value=Decimal(z),
        stats=_stats(),
        multiplier=Decimal("2.5"),
    )

    assert outcome.classification is expected_classification
    assert outcome.severity is expected_severity


def test_zero_sd_equal_value_is_normal() -> None:
    outcome = classify_value(
        use_case=UseCase.LEAD_TIME,
        value=Decimal("5"),
        stats=_stats(sd="0", mean="5"),
        multiplier=Decimal("2.5"),
    )

    assert outcome.classification is Classification.NORMAL
    assert outcome.severity is Severity.NONE
    assert outcome.standardized_deviation is None


def test_zero_sd_differing_value_abstains() -> None:
    outcome = classify_value(
        use_case=UseCase.LEAD_TIME,
        value=Decimal("5.01"),
        stats=_stats(sd="0", mean="5"),
        multiplier=Decimal("2.5"),
    )

    assert outcome.classification is Classification.INSUFFICIENT_DATA
    assert outcome.severity is Severity.NONE
    assert outcome.standardized_deviation is None


def test_engine_retains_baseline_evidence_for_zero_sd_abstention(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _lead(f"H-{index}", days=4, delivered_on=date(2026, 1, index)) for index in range(1, 4)
    ]
    observations.append(_lead("C-1", days=7, delivered_on=date(2026, 6, 10)))

    result = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)[0]

    assert result.classification is Classification.INSUFFICIENT_DATA
    assert result.severity is Severity.NONE
    assert result.baseline_basis is BaselineBasis.SUPPLIER
    assert result.baseline_value == Decimal("4.000000")
    assert result.deviation_value == Decimal("3.000000")
    assert result.evidence.mean == Decimal("4.000000")
    assert result.evidence.sample_standard_deviation == Decimal("0.000000")
    assert result.evidence.standardized_deviation is None


def test_zero_sd_equal_candidate_is_normal_through_engine(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _lead(f"H-{index}", days=4, delivered_on=date(2026, 1, index)) for index in range(1, 4)
    ]
    observations.append(_lead("C-1", days=4, delivered_on=date(2026, 6, 10)))

    result = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)[0]

    assert result.classification is Classification.NORMAL
    assert result.severity is Severity.NONE
    assert result.deviation_value == Decimal("0.000000")
    assert result.evidence.standardized_deviation is None


# ----------------------------------------------------------------------
# Engine integration per use case
# ----------------------------------------------------------------------
def test_engine_classifies_lead_time_anomaly_with_full_evidence(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _lead("H-1", days=0, delivered_on=date(2026, 1, 1)),
        _lead("H-2", days=3, delivered_on=date(2026, 1, 2)),
        _lead("H-3", days=6, delivered_on=date(2026, 1, 3)),
        _lead("C-1", days=20, delivered_on=date(2026, 6, 10)),
    ]

    result = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)[0]

    assert result.use_case is UseCase.LEAD_TIME
    assert result.entity_type == "delivery"
    assert result.entity_id == "C-1"
    assert result.supplier_id == "SUP-1"
    assert result.detection_period_start == date(2026, 6, 1)
    assert result.detection_period_end == date(2026, 6, 30)
    assert result.classification is Classification.ANOMALY
    assert result.severity is Severity.HIGH
    assert result.baseline_basis is BaselineBasis.SUPPLIER
    assert result.baseline_value == Decimal("3.000000")
    assert result.deviation_value == Decimal("17.000000")
    assert result.baseline_sample_count == 3
    assert result.detection_method == "deterministic"
    assert result.detection_version == catalog.detection_version
    assert result.evidence.window_start == date(2025, 6, 1)
    assert result.evidence.window_end == date(2026, 5, 31)
    assert result.evidence.multiplier == Decimal("2.5")
    assert result.evidence.minimum_samples == 3
    assert result.evidence.sample_count == 3
    assert result.evidence.supplier_sample_count == 3
    assert result.evidence.category_sample_count == 3
    assert result.evidence.mean == Decimal("3.000000")
    assert result.evidence.sample_standard_deviation == Decimal("3.000000")
    assert result.evidence.standardized_deviation == Decimal("5.666667")


def test_engine_classifies_response_time_anomaly(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _quote("H-1", days=0, quoted_on=date(2026, 1, 1)),
        _quote("H-2", days=3, quoted_on=date(2026, 1, 2)),
        _quote("H-3", days=6, quoted_on=date(2026, 1, 3)),
        _quote("C-1", days=20, quoted_on=date(2026, 6, 10)),
    ]

    result = classify(UseCase.RESPONSE_TIME, date(2026, 6, 1), observations, catalog)[0]

    assert result.entity_type == "quote"
    assert result.classification is Classification.ANOMALY
    assert result.severity is Severity.HIGH
    assert result.deviation_value == Decimal("17.000000")


def test_engine_classifies_price_deviation_two_sided_with_equality_normal(
    tmp_path: Path,
) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _price("H-1", po_amount="1", ordered_on=date(2026, 1, 1)),
        _price("H-2", po_amount="1.03", ordered_on=date(2026, 1, 2)),
        _price("H-3", po_amount="1.06", ordered_on=date(2026, 1, 3)),
        # mean 0.03, sd 0.03 -> z = +2.5 exactly (equality is NORMAL)
        _price("C-EQ", po_amount="1.105", ordered_on=date(2026, 6, 10)),
        # z = 8/3 > 2.5 -> LOW anomaly
        _price("C-UP", po_amount="1.11", ordered_on=date(2026, 6, 11)),
        # z = -3.0 -> two-sided anomaly LOW
        _price("C-DOWN", po_amount="0.94", ordered_on=date(2026, 6, 12)),
    ]

    results = classify(UseCase.PRICE_DEVIATION, date(2026, 6, 1), observations, catalog)
    by_id = {result.entity_id: result for result in results}

    assert list(by_id) == ["C-DOWN", "C-EQ", "C-UP"]
    assert by_id["C-EQ"].classification is Classification.NORMAL
    assert by_id["C-EQ"].severity is Severity.NONE
    assert by_id["C-EQ"].evidence.standardized_deviation == Decimal("2.500000")
    assert by_id["C-UP"].classification is Classification.ANOMALY
    assert by_id["C-UP"].severity is Severity.LOW
    assert by_id["C-DOWN"].classification is Classification.ANOMALY
    assert by_id["C-DOWN"].severity is Severity.LOW
    assert by_id["C-DOWN"].deviation_value == Decimal("-0.090000")
    assert by_id["C-UP"].entity_type == "purchase_order"


def test_engine_early_delivery_and_fast_response_are_normal(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _lead("H-1", days=0, delivered_on=date(2026, 1, 1)),
        _lead("H-2", days=3, delivered_on=date(2026, 1, 2)),
        _lead("H-3", days=6, delivered_on=date(2026, 1, 3)),
        _lead("C-1", days=-5, delivered_on=date(2026, 6, 10)),
    ]

    result = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)[0]

    assert result.classification is Classification.NORMAL
    assert result.severity is Severity.NONE
    assert result.evidence.standardized_deviation == Decimal("-2.666667")


def test_ineligible_records_are_excluded_from_baseline_and_candidates(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [
        _price("H-1", po_amount="1", ordered_on=date(2026, 1, 1)),
        _price("H-2", po_amount="1.03", ordered_on=date(2026, 1, 2)),
        _price("H-3", po_amount="1.06", ordered_on=date(2026, 1, 3)),
        _price(
            "H-ZERO",
            po_amount="1.5",
            quote_amount="0",
            ordered_on=date(2026, 1, 4),
        ),
        _price(
            "H-CURR",
            po_amount="1.5",
            ordered_on=date(2026, 1, 5),
            quote_currency="EUR",
        ),
        _price("C-ZERO", po_amount="2", quote_amount="0", ordered_on=date(2026, 6, 1)),
        _price("C-CURR", po_amount="2", ordered_on=date(2026, 6, 2), po_currency="EUR"),
        _price("C-OK", po_amount="1.11", ordered_on=date(2026, 6, 3)),
    ]

    results = classify(UseCase.PRICE_DEVIATION, date(2026, 6, 1), observations, catalog)

    assert [result.entity_id for result in results] == ["C-OK"]
    assert results[0].evidence.supplier_sample_count == 3
    assert results[0].evidence.sample_count == 3


def test_shipped_thresholds_require_twenty_samples(tmp_path: Path) -> None:
    shipped = load_anomaly_threshold_catalog(SHIPPED_CATALOG)
    dates = _history_dates(19)
    observations = [
        _lead(f"H-{index}", days=index, delivered_on=when, supplier="SUP-9")
        for index, when in enumerate(dates)
    ]
    observations.append(_lead("C-1", days=100, delivered_on=date(2026, 6, 10), supplier="SUP-9"))

    thin = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, shipped)
    assert thin[0].classification is Classification.INSUFFICIENT_DATA
    assert thin[0].evidence.supplier_sample_count == 19

    observations.append(
        _lead("H-19", days=19, delivered_on=_history_dates(20)[19], supplier="SUP-9")
    )
    resolved = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, shipped)
    assert resolved[0].classification is Classification.ANOMALY
    assert resolved[0].evidence.sample_count == 20
    assert resolved[0].evidence.minimum_samples == 20


# ----------------------------------------------------------------------
# Traceability, determinism, and error behavior
# ----------------------------------------------------------------------
def test_config_changes_take_effect_and_are_recorded_without_code_change(
    tmp_path: Path,
) -> None:
    low_catalog = _catalog(tmp_path, filename="low.yaml", multiplier="2.5", minimum_samples=3)
    high_catalog = _catalog(tmp_path, filename="high.yaml", multiplier="3.0", minimum_samples=3)
    observations = [
        _lead("H-1", days=0, delivered_on=date(2026, 1, 1)),
        _lead("H-2", days=3, delivered_on=date(2026, 1, 2)),
        _lead("H-3", days=6, delivered_on=date(2026, 1, 3)),
        _lead("C-1", days=11, delivered_on=date(2026, 6, 10)),
    ]

    low = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, low_catalog)[0]
    high = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, high_catalog)[0]

    assert low.classification is Classification.ANOMALY
    assert low.severity is Severity.LOW
    assert low.evidence.multiplier == Decimal("2.5")
    assert high.classification is Classification.NORMAL
    assert high.severity is Severity.NONE
    assert high.evidence.multiplier == Decimal("3.0")
    assert low.detection_version != high.detection_version
    assert low.detection_version == low_catalog.detection_version
    assert high.detection_version == high_catalog.detection_version


def test_results_are_deterministically_ordered_and_repeatable(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    history = [
        _lead("H-1", days=0, delivered_on=date(2026, 1, 1)),
        _lead("H-2", days=3, delivered_on=date(2026, 1, 2)),
        _lead("H-3", days=6, delivered_on=date(2026, 1, 3)),
    ]
    candidates = [
        _lead("C-3", days=20, delivered_on=date(2026, 6, 12)),
        _lead("C-1", days=1, delivered_on=date(2026, 6, 10)),
        _lead("C-2", days=9, delivered_on=date(2026, 6, 11)),
    ]
    observations = [*history, *candidates]
    snapshot = list(observations)

    first = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)
    second = classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)

    assert [result.entity_id for result in first] == ["C-1", "C-2", "C-3"]
    assert first == second
    assert observations == snapshot
    with pytest.raises(FrozenInstanceError):
        candidates[0].delivered_on = date(2026, 6, 20)  # type: ignore[misc]


def test_invalid_detection_month_is_rejected(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)

    with pytest.raises(AnomalyContractError) as excinfo:
        classify(UseCase.LEAD_TIME, date(2026, 6, 15), [], catalog)
    assert excinfo.value.code == "ANOMALY_PERIOD_INVALID"


def test_mismatched_observation_type_is_rejected(tmp_path: Path) -> None:
    catalog = _catalog(tmp_path, minimum_samples=3)
    observations = [_price("PO-1", po_amount="1", ordered_on=date(2026, 6, 1))]

    with pytest.raises(AnomalyContractError) as excinfo:
        classify(UseCase.LEAD_TIME, date(2026, 6, 1), observations, catalog)
    assert excinfo.value.code == "ANOMALY_OBSERVATION_INVALID"


def test_entity_type_mapping_covers_every_use_case() -> None:
    assert set(ENTITY_TYPE_BY_USE_CASE) == set(UseCase)
    assert ENTITY_TYPE_BY_USE_CASE[UseCase.PRICE_DEVIATION] == "purchase_order"
    assert ENTITY_TYPE_BY_USE_CASE[UseCase.LEAD_TIME] == "delivery"
    assert ENTITY_TYPE_BY_USE_CASE[UseCase.RESPONSE_TIME] == "quote"


def test_anomaly_modules_have_no_storage_network_clock_or_file_write_dependencies() -> None:
    package = REPO_ROOT / "src" / "app" / "modules" / "sourcing" / "anomaly"
    forbidden_modules = (
        "sqlalchemy",
        "psycopg",
        "sqlite3",
        "httpx",
        "requests",
        "socket",
        "urllib",
        "subprocess",
        "random",
        "time",
        "os",
        "pathlib",
        "app.workers",
        "app.modules.sourcing.persistence",
        "app.modules.sourcing.analytics",
    )
    forbidden_calls = {
        "open",
        "write_text",
        "write_bytes",
        "now",
        "today",
        "utcnow",
    }
    for source in sorted(package.glob("*.py")):
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_modules), (
                        f"{source.name} imports forbidden module {alias.name!r}"
                    )
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                assert not module.startswith(forbidden_modules), (
                    f"{source.name} imports from forbidden module {module!r}"
                )
                if module == "datetime":
                    assert all(alias.name in {"date", "timedelta"} for alias in node.names), (
                        f"{source.name} imports a clock-capable datetime symbol"
                    )
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    assert node.func.id not in forbidden_calls, (
                        f"{source.name} calls forbidden function {node.func.id!r}"
                    )
                elif isinstance(node.func, ast.Attribute):
                    assert node.func.attr not in forbidden_calls, (
                        f"{source.name} calls forbidden method {node.func.attr!r}"
                    )
