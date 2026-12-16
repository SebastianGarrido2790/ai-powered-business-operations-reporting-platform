"""Anomaly threshold catalog loading, validation, and identity tests (SDD 002)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml  # type: ignore[import-untyped]
from pydantic import ValidationError

from app.modules.sourcing.config.anomaly_thresholds import (
    RULES_VERSION,
    AnomalyThresholdCatalog,
    AnomalyThresholdConfigError,
    FallbackBehavior,
    UseCase,
    load_anomaly_threshold_catalog,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIPPED_CATALOG = REPO_ROOT / "config" / "anomaly_thresholds.yaml"


def _entry(
    use_case: str = "price_deviation",
    *,
    multiplier: object = "2.5",
    minimum_samples: object = 20,
    fallback: object = "category_then_insufficient",
) -> dict[str, Any]:
    return {
        "use_case": use_case,
        "multiplier": multiplier,
        "minimum_samples": minimum_samples,
        "fallback": fallback,
    }


def _catalog(
    *entries: Mapping[str, Any],
    version: object = 1,
    catalog_version: object = "1.0.0",
) -> dict[str, Any]:
    return {
        "version": version,
        "catalog_version": catalog_version,
        "thresholds": [dict(entry) for entry in entries],
    }


def _default_entries() -> list[dict[str, Any]]:
    return [
        _entry("price_deviation"),
        _entry("lead_time"),
        _entry("response_time"),
    ]


def _write(path: Path, payload: Mapping[str, Any], *, raw: str | None = None) -> Path:
    if raw is not None:
        path.write_text(raw, encoding="utf-8")
    else:
        path.write_text(yaml.safe_dump(dict(payload), sort_keys=False), encoding="utf-8")
    return path


def _load(tmp_path: Path, payload: Mapping[str, Any]) -> AnomalyThresholdCatalog:
    return load_anomaly_threshold_catalog(_write(tmp_path / "thresholds.yaml", payload))


def test_shipped_catalog_loads_with_approved_values() -> None:
    catalog = load_anomaly_threshold_catalog(SHIPPED_CATALOG)

    assert catalog.version == 1
    assert catalog.catalog_version == "1.0.0"
    assert len(catalog.thresholds) == 3
    by_use_case = {rule.use_case: rule for rule in catalog.thresholds}
    assert set(by_use_case) == set(UseCase)
    for rule in catalog.thresholds:
        assert rule.multiplier == Decimal("2.5")
        assert rule.minimum_samples == 20
        assert rule.fallback is FallbackBehavior.CATEGORY_THEN_INSUFFICIENT
    assert len(catalog.catalog_hash) == 64
    assert catalog.detection_version == (f"{RULES_VERSION}+1.0.0+{catalog.catalog_hash[:12]}")


def test_catalog_is_immutable() -> None:
    catalog = load_anomaly_threshold_catalog(SHIPPED_CATALOG)

    with pytest.raises(ValidationError):
        catalog.catalog_version = "9.9.9"
    with pytest.raises(ValidationError):
        catalog.thresholds[0].multiplier = Decimal("1")


def test_missing_file_is_rejected_with_a_stable_code(tmp_path: Path) -> None:
    with pytest.raises(AnomalyThresholdConfigError) as excinfo:
        load_anomaly_threshold_catalog(tmp_path / "absent.yaml")
    assert excinfo.value.code == "ANOMALY_CONFIG_MISSING"


def test_malformed_yaml_is_rejected_with_a_stable_code(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "thresholds.yaml",
        {},
        raw="version: 1\nthresholds: [\n",
    )
    with pytest.raises(AnomalyThresholdConfigError) as excinfo:
        load_anomaly_threshold_catalog(path)
    assert excinfo.value.code == "ANOMALY_CONFIG_MALFORMED"


@pytest.mark.parametrize("payload", [[], "not-a-map", 42, None])
def test_top_level_must_be_a_mapping(tmp_path: Path, payload: object) -> None:
    path = _write(tmp_path / "thresholds.yaml", {}, raw=yaml.safe_dump(payload))
    with pytest.raises(AnomalyThresholdConfigError) as excinfo:
        load_anomaly_threshold_catalog(path)
    assert excinfo.value.code == "ANOMALY_CONFIG_INVALID"


@pytest.mark.parametrize(
    "payload",
    [
        {**_catalog(*_default_entries()), "unexpected": True},
        _catalog(_entry("price_deviation"), _entry("lead_time")),
        _catalog(
            _entry("price_deviation"),
            _entry("price_deviation"),
            _entry("lead_time"),
            _entry("response_time"),
        ),
        _catalog(
            _entry("price_deviation"),
            _entry("lead_time"),
            _entry("response_time"),
            _entry("invented_metric"),
        ),
        _catalog(*_default_entries(), version=2),
        _catalog(*_default_entries(), catalog_version="1.0"),
        _catalog(
            _entry("price_deviation", fallback="global_fallback"),
            _entry("lead_time"),
            _entry("response_time"),
        ),
    ],
)
def test_schema_coverage_and_version_failures_are_rejected(
    tmp_path: Path, payload: Mapping[str, Any]
) -> None:
    with pytest.raises(AnomalyThresholdConfigError) as excinfo:
        _load(tmp_path, payload)
    assert excinfo.value.code == "ANOMALY_CONFIG_INVALID"


@pytest.mark.parametrize(
    "multiplier",
    [2.5, 2, True, None, "abc", "0", "0.0", "-2.5", "2.5.1", ""],
)
def test_multiplier_must_be_a_positive_decimal_string(tmp_path: Path, multiplier: object) -> None:
    payload = _catalog(
        _entry("price_deviation", multiplier=multiplier),
        _entry("lead_time"),
        _entry("response_time"),
    )
    with pytest.raises(AnomalyThresholdConfigError) as excinfo:
        _load(tmp_path, payload)
    assert excinfo.value.code == "ANOMALY_CONFIG_INVALID"


@pytest.mark.parametrize("minimum_samples", [0, -1, True, 20.0, "20", None])
def test_minimum_samples_must_be_a_positive_integer(
    tmp_path: Path, minimum_samples: object
) -> None:
    payload = _catalog(
        _entry("price_deviation", minimum_samples=minimum_samples),
        _entry("lead_time"),
        _entry("response_time"),
    )
    with pytest.raises(AnomalyThresholdConfigError) as excinfo:
        _load(tmp_path, payload)
    assert excinfo.value.code == "ANOMALY_CONFIG_INVALID"


def test_one_invalid_entry_rejects_the_whole_catalog_atomically(tmp_path: Path) -> None:
    payload = _catalog(
        _entry("price_deviation"),
        _entry("lead_time", minimum_samples=0),
        _entry("response_time"),
    )
    with pytest.raises(AnomalyThresholdConfigError):
        _load(tmp_path, payload)


def test_diagnostics_are_sanitized(tmp_path: Path) -> None:
    marker = "SECRET_RAW_MULTIPLIER_9371"
    path = _write(
        tmp_path / "thresholds.yaml",
        _catalog(
            _entry("price_deviation", multiplier=marker),
            _entry("lead_time"),
            _entry("response_time"),
        ),
    )
    with pytest.raises(AnomalyThresholdConfigError) as excinfo:
        load_anomaly_threshold_catalog(path)
    message = str(excinfo.value)
    assert marker not in message
    assert str(tmp_path) not in message
    assert "Traceback" not in message


def test_hash_and_detection_version_change_when_thresholds_change(tmp_path: Path) -> None:
    baseline = load_anomaly_threshold_catalog(SHIPPED_CATALOG)
    changed = _load(
        tmp_path,
        _catalog(
            _entry("price_deviation", multiplier="3.0"),
            _entry("lead_time"),
            _entry("response_time"),
        ),
    )

    assert changed.catalog_hash != baseline.catalog_hash
    assert changed.detection_version != baseline.detection_version


def test_catalog_version_changes_detection_version_only(tmp_path: Path) -> None:
    baseline = load_anomaly_threshold_catalog(SHIPPED_CATALOG)
    reversioned = _load(
        tmp_path,
        _catalog(*_default_entries(), catalog_version="1.0.1"),
    )

    assert reversioned.catalog_hash == baseline.catalog_hash
    assert reversioned.detection_version != baseline.detection_version


def test_entry_order_does_not_change_identity(tmp_path: Path) -> None:
    baseline = load_anomaly_threshold_catalog(SHIPPED_CATALOG)
    reversed_payload = _catalog(
        _entry("response_time"),
        _entry("lead_time"),
        _entry("price_deviation"),
    )
    reordered = _load(tmp_path, reversed_payload)

    assert reordered.catalog_hash == baseline.catalog_hash
    assert reordered.detection_version == baseline.detection_version
