"""Unit tests for the M4 synthetic dataset generator (SDD 001).

Governed by:
- SDD 001 AC-01–AC-10: deterministic generation, fixed parameters, composition,
  independent per-use-case labels, edge cases, and the committed manifest.
- FR-DF-10–FR-DF-12: ~8% anomaly rate, 20/50/30 severity, strong/subtle classes.
- INV-010: labels and metrics are deterministic, testable, and traceable.
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, cast

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
GENERATOR_PATH = PROJECT_ROOT / "data" / "synthetic" / "generator.py"
MANIFEST_PATH = PROJECT_ROOT / "data" / "synthetic" / "manifest.json"


def _load_generator() -> Any:
    spec = importlib.util.spec_from_file_location("m4_synthetic_generator", GENERATOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


generator = _load_generator()


@pytest.fixture(scope="module")
def dataset() -> dict[str, Any]:
    return cast(
        dict[str, Any],
        generator.build_dataset(generator.DEFAULT_SEED, generator.DEFAULT_CUTOFF),
    )


def test_default_parameters_are_fixed() -> None:
    assert generator.DEFAULT_SEED == 20261214
    assert generator.DEFAULT_CUTOFF == "2026-11-30T23:59:00Z"


def test_counts_within_declared_bands(dataset: dict[str, Any]) -> None:
    manifest = dataset["manifest"]
    counts = manifest["counts"]
    for entity, (low, high) in generator.COUNT_BANDS.items():
        assert low <= counts[entity] <= high, entity
    assert counts["supplier"] == 12


def test_horizon_is_eighteen_consecutive_months(dataset: dict[str, Any]) -> None:
    parameters = dataset["manifest"]["parameters"]
    assert parameters["horizon_months"] == 18
    assert parameters["period_start"] == "2025-06"
    assert parameters["period_end"] == "2026-11"
    assert parameters["cutoff"] == generator.DEFAULT_CUTOFF


def test_twelve_suppliers_across_three_categories(dataset: dict[str, Any]) -> None:
    suppliers = dataset["suppliers"]
    assert len(suppliers) == 12
    categories = Counter(str(supplier["category"]) for supplier in suppliers)
    assert set(categories) == {"COMPONENTS", "SERVICES", "LOGISTICS"}
    assert categories["COMPONENTS"] == 5
    assert categories["SERVICES"] == 4
    assert categories["LOGISTICS"] == 3


def test_every_supplier_is_visibly_synthetic(dataset: dict[str, Any]) -> None:
    for supplier in dataset["suppliers"]:
        assert str(supplier["record_id"]).startswith(generator.SYNTHETIC_PREFIX)
        assert str(supplier["name"]).startswith("Synthetic")


def test_anomaly_rate_within_five_to_ten_percent(dataset: dict[str, Any]) -> None:
    for name, metrics in dataset["manifest"]["use_cases"].items():
        rate = metrics["rate"]
        assert 0.05 <= rate <= 0.10, (name, rate)
        expected = round(metrics["eligible"] * generator.ANOMALY_RATE)
        assert abs(metrics["anomalies"] - expected) <= 3, (name, metrics["anomalies"], expected)


def test_severity_mix_is_roughly_twenty_fifty_thirty(dataset: dict[str, Any]) -> None:
    for name, metrics in dataset["manifest"]["use_cases"].items():
        severity = metrics["severity"]
        total = sum(severity.values())
        assert total == metrics["anomalies"]
        assert abs(severity["HIGH"] / total - 0.20) <= 0.05, name
        assert abs(severity["MEDIUM"] / total - 0.50) <= 0.05, name
        assert abs(severity["LOW"] / total - 0.30) <= 0.05, name


def test_both_magnitude_classes_present(dataset: dict[str, Any]) -> None:
    for name, metrics in dataset["manifest"]["use_cases"].items():
        magnitude = metrics["magnitude"]
        assert magnitude["strong"] > 0, name
        assert magnitude["subtle"] > 0, name


def test_labels_are_stable_and_complete(dataset: dict[str, Any]) -> None:
    labels = dataset["manifest"]["anomalies"]
    assert labels
    required = {"use_case", "entity", "key", "supplier_code", "severity", "magnitude", "metric"}
    for label in labels:
        assert required <= set(label)
        assert label["severity"] in {"HIGH", "MEDIUM", "LOW"}
        assert label["magnitude"] in {"strong", "subtle"}
        assert label["use_case"] in {"price_deviation", "lead_time", "response_time"}
    keys = [(label["use_case"], label["key"]) for label in labels]
    assert len(keys) == len(set(keys))


def test_use_case_labels_are_independent(dataset: dict[str, Any]) -> None:
    labels = dataset["manifest"]["anomalies"]
    keys_by_use_case: dict[str, set[str]] = {}
    for label in labels:
        keys_by_use_case.setdefault(str(label["use_case"]), set()).add(str(label["key"]))
    for name, keys in keys_by_use_case.items():
        for other, other_keys in keys_by_use_case.items():
            if name >= other:
                continue
            assert keys.isdisjoint(other_keys), (name, other)


def test_documented_edge_cases_present(dataset: dict[str, Any]) -> None:
    edge = dataset["manifest"]["edge_cases"]
    assert len(edge["thin_suppliers"]) >= 2
    assert len(edge["inactive_suppliers"]) >= 1
    assert edge["insufficient_data"]
    assert edge["missing_dates"]
    assert edge["partial_deliveries"]
    assert edge["cancelled_pos"]
    assert edge["unlinked"]


def test_thin_suppliers_have_small_eligible_counts(dataset: dict[str, Any]) -> None:
    edge = dataset["manifest"]["edge_cases"]
    metrics = dataset["manifest"]["use_cases"]
    for supplier in edge["thin_suppliers"]:
        counts = [
            metrics[name]["per_supplier"].get(supplier, {}).get("eligible", 0) for name in metrics
        ]
        assert max(counts) < 20, (supplier, counts)


def test_manifest_records_parameters_hash(dataset: dict[str, Any]) -> None:
    manifest = dataset["manifest"]
    parameters = manifest["parameters"]
    expected = hashlib.sha256(generator._canonical_json(parameters).encode("utf-8")).hexdigest()
    assert manifest["parameters_hash"] == f"sha256:{expected}"


def test_determinism_and_hash_sensitivity(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    changed = tmp_path / "changed"
    for directory in (first, second):
        generator.write_dataset(
            generator.build_dataset(generator.DEFAULT_SEED, generator.DEFAULT_CUTOFF),
            directory / "generated",
            directory / "manifest.json",
        )
    generator.write_dataset(
        generator.build_dataset(generator.DEFAULT_SEED + 1, generator.DEFAULT_CUTOFF),
        changed / "generated",
        changed / "manifest.json",
    )

    for name in generator.CSV_COLUMNS:
        assert (first / "generated" / name).read_bytes() == (
            second / "generated" / name
        ).read_bytes()
    assert (first / "manifest.json").read_bytes() == (second / "manifest.json").read_bytes()

    original = json.loads((first / "manifest.json").read_text(encoding="utf-8"))
    altered = json.loads((changed / "manifest.json").read_text(encoding="utf-8"))
    assert original["parameters_hash"] != altered["parameters_hash"]


def test_csv_rows_match_manifest_counts_and_origin(dataset: dict[str, Any], tmp_path: Path) -> None:
    generator.write_dataset(dataset, tmp_path / "generated", tmp_path / "manifest.json")
    counts = dataset["manifest"]["counts"]
    for filename, entity in generator.ENTITY_FOR_FILE.items():
        with (tmp_path / "generated" / filename).open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        assert len(rows) == counts[entity], filename
        assert tuple(rows[0].keys()) == generator.CSV_COLUMNS[filename]
        assert all(row["data_origin"] == "synthetic" for row in rows)
        assert all(row["record_id"] for row in rows)


def test_missing_dates_stay_blank_not_fabricated(dataset: dict[str, Any], tmp_path: Path) -> None:
    generator.write_dataset(dataset, tmp_path / "generated", tmp_path / "manifest.json")
    missing = dataset["manifest"]["edge_cases"]["missing_dates"]
    keys = {str(item["key"]) for item in missing}
    found = 0
    with (tmp_path / "generated" / "purchase_orders.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        for row in csv.DictReader(handle):
            if row["po_number"] in keys:
                assert row["committed_delivery_date"] == ""
                found += 1
    with (tmp_path / "generated" / "deliveries.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["delivery_no"] in keys:
                assert row["delivered_on"] == ""
                found += 1
    assert found > 0


def test_invalid_parameters_fail_before_writing(tmp_path: Path) -> None:
    with pytest.raises(generator.DatasetParameterError):
        generator.build_dataset(-1, generator.DEFAULT_CUTOFF)
    with pytest.raises(generator.DatasetParameterError):
        generator.build_dataset(generator.DEFAULT_SEED, "not-a-date")
    # A failed build must not create a manifest.
    target = tmp_path / "manifest.json"
    with pytest.raises(generator.DatasetParameterError):
        generator.build_dataset(-1, generator.DEFAULT_CUTOFF)
    assert not target.exists()


def test_cli_writes_and_reports(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = generator.main(
        [
            "--output-dir",
            str(tmp_path / "generated"),
            "--manifest",
            str(tmp_path / "manifest.json"),
        ]
    )
    assert code == 0
    output = capsys.readouterr().out
    assert "parameters_hash=sha256:" in output
    assert (tmp_path / "manifest.json").is_file()
    for name in generator.CSV_COLUMNS:
        assert (tmp_path / "generated" / name).is_file()


def test_cli_reports_invalid_parameters(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = generator.main(
        [
            "--output-dir",
            str(tmp_path / "generated"),
            "--manifest",
            str(tmp_path / "manifest.json"),
            "--cutoff",
            "not-a-date",
        ]
    )
    assert code == 2
    assert "error:" in capsys.readouterr().err


def test_committed_manifest_matches_generator_output() -> None:
    """The tracked manifest must equal a fresh build; drift is a defect."""
    committed = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    fresh = generator.build_dataset(generator.DEFAULT_SEED, generator.DEFAULT_CUTOFF)["manifest"]
    assert committed == fresh
