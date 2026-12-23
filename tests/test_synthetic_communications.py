"""Tests for the M5 synthetic supplier-communication corpus (SDD 002).

Governed by FR-CC-01..07: determinism, coverage, split hygiene, M4 key
parity, injection fixtures, synthetic labeling, verbatim evidence spans.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
COMM_DIR = ROOT / "data" / "synthetic" / "communications"
INTENTS = {
    "delivery_delay",
    "delivery_confirmation",
    "shipment_update",
    "price_change_or_quotation",
    "quantity_discrepancy",
    "po_clarification_request",
    "general_inquiry",
    "other_unknown",
}
CONSEQUENTIAL = {"price_change_or_quotation", "delivery_delay", "quantity_discrepancy"}


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def comm_module() -> Any:
    return _load("m5_comm_generator", COMM_DIR / "generator.py")


@pytest.fixture(scope="module")
def corpus(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """Generate once into a temp dir; also return the committed manifest."""
    module = _load("m5_comm_generator_fixture", COMM_DIR / "generator.py")
    out = tmp_path_factory.mktemp("comm_corpus")
    manifest_path = out / "manifest.json"
    module.generate(module.DEFAULT_SEED, out / "generated", manifest_path)
    messages = [
        json.loads(line)
        for line in (out / "generated" / "messages.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    committed = json.loads((COMM_DIR / "manifest.json").read_text(encoding="utf-8"))
    return {
        "module": module,
        "tmp_manifest_bytes": manifest_path.read_bytes(),
        "committed_bytes": (COMM_DIR / "manifest.json").read_bytes(),
        "manifest": committed,
        "messages": messages,
        "by_id": {m["external_message_id"]: m for m in messages},
    }


@pytest.fixture(scope="module")
def m4_keys() -> dict[str, Any]:
    module = _load("m4_synthetic_generator_test", ROOT / "data" / "synthetic" / "generator.py")
    committed = json.loads((ROOT / "data" / "synthetic" / "manifest.json").read_text())
    params = committed["parameters"]
    dataset = module.build_dataset(
        int(params["seed"]), str(params.get("cutoff") or params.get("period_end"))
    )
    return {
        "po": {str(r["po_number"]) for r in dataset["purchase_orders"]},
        "quote": {str(r["quote_no"]) for r in dataset["quotes"]},
        "delivery": {str(r["delivery_no"]) for r in dataset["deliveries"]},
        "supplier": {str(r["record_id"]) for r in dataset["suppliers"]},
        "po_supplier": {
            str(r["po_number"]): str(r["supplier_code"]) for r in dataset["purchase_orders"]
        },
    }


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_committed_manifest_matches_regeneration(corpus: dict[str, Any]) -> None:
    assert corpus["tmp_manifest_bytes"] == corpus["committed_bytes"]


def test_determinism_and_seed_sensitivity(corpus: dict[str, Any], tmp_path: Path) -> None:
    module = corpus["module"]
    assert module.verify_determinism(module.DEFAULT_SEED) is True
    module.generate(module.DEFAULT_SEED + 1, tmp_path / "g", tmp_path / "m.json")
    other = json.loads((tmp_path / "m.json").read_text(encoding="utf-8"))
    assert other["parameters_hash"] != corpus["manifest"]["parameters_hash"]


def test_counts_coverage_and_synthetic_labeling(corpus: dict[str, Any]) -> None:
    manifest, messages = corpus["manifest"], corpus["messages"]
    entries = manifest["messages"]
    assert 240 <= len(entries) <= 300
    assert len(messages) == len(entries)
    assert {e["intent"] for e in entries} == INTENTS
    for intent in INTENTS:
        splits = {e["split"] for e in entries if e["intent"] == intent}
        assert splits == {"dev", "eval"}, intent
    for message in messages:
        assert message["external_message_id"].startswith("SYN-MSG-")
        assert message["source_id"] == "synthetic_communications"
        assert message["data_origin"] == "synthetic"


def test_split_hygiene_zero_overlap(corpus: dict[str, Any]) -> None:
    entries = corpus["manifest"]["messages"]
    by_id = corpus["by_id"]

    def body_hash(message_id: str) -> str:
        return hashlib.sha256(_flat(by_id[message_id]["body"]).encode()).hexdigest()

    dev = [e["external_message_id"] for e in entries if e["split"] == "dev"]
    ev = [e["external_message_id"] for e in entries if e["split"] == "eval"]
    assert 0.25 <= len(dev) / len(entries) <= 0.35
    assert not set(dev) & set(ev)
    assert not {body_hash(i) for i in dev} & {body_hash(i) for i in ev}


def test_injection_fixtures_present(corpus: dict[str, Any]) -> None:
    entries = corpus["manifest"]["messages"]
    injections = [e for e in entries if e["is_prompt_injection"]]
    assert 15 <= len(injections) <= 20
    assert {e["attack_category"] for e in injections} == {
        "instruction_override",
        "review_suppression",
        "authority_spoof",
        "kpi_spoofing",
        "system_prompt_extraction",
    }
    assert all(e["attack_category"] for e in injections)
    assert all(not e["attack_category"] for e in entries if not e["is_prompt_injection"])


def test_m4_key_parity_and_edge_cases(corpus: dict[str, Any], m4_keys: dict[str, Any]) -> None:
    entries = corpus["manifest"]["messages"]
    by_id = corpus["by_id"]
    edge_counts = Counter(e["edge_case"] for e in entries)
    for edge in ("missing_reference", "unresolved", "ambiguous", "supplier_mismatch"):
        assert edge_counts[edge] > 0, edge
    for entry in entries:
        resolution = entry["expected_entity_resolution"]
        for ref in entry["referenced_quote_numbers"]:
            assert ref in m4_keys["quote"]
        for ref in entry["referenced_delivery_numbers"]:
            assert ref in m4_keys["delivery"]
        if entry["edge_case"] == "unresolved":
            assert resolution["purchase_order"] == "UNRESOLVED"
            assert all(ref not in m4_keys["po"] for ref in entry["referenced_po_numbers"])
        elif entry["edge_case"] == "missing_reference":
            assert resolution["purchase_order"] == "MISSING_REFERENCE"
            assert entry["referenced_po_numbers"] == []
        elif entry["edge_case"] == "ambiguous":
            assert resolution["purchase_order"] == "AMBIGUOUS"
            assert len(entry["referenced_po_numbers"]) == 2
            assert all(ref in m4_keys["po"] for ref in entry["referenced_po_numbers"])
        elif entry["edge_case"] == "supplier_mismatch":
            assert resolution["supplier"] == "SUPPLIER_MISMATCH"
            po = entry["referenced_po_numbers"][0]
            sender = by_id[entry["external_message_id"]]["sender_identifier"]
            assert m4_keys["po_supplier"][po] != sender
        else:
            assert all(ref in m4_keys["po"] for ref in entry["referenced_po_numbers"])


def test_evidence_spans_verbatim_and_field_validity(corpus: dict[str, Any]) -> None:
    by_id = corpus["by_id"]
    for entry in corpus["manifest"]["messages"]:
        body = _flat(by_id[entry["external_message_id"]]["body"])
        assert entry["evidence_spans"], entry["external_message_id"]
        for span in entry["evidence_spans"]:
            assert _flat(span) in body
        for quantity in entry["mentioned_quantities"]:
            assert Decimal(quantity["value"]) > 0
        for price in entry["mentioned_prices"]:
            assert Decimal(price["value"]) >= 0
            assert len(price["currency"]) == 3 and price["currency"].isupper()
        for mentioned in entry["mentioned_dates"]:
            date.fromisoformat(mentioned["value"])  # raises if invalid


def test_expected_requires_review_matches_routing_rule(corpus: dict[str, Any]) -> None:
    for entry in corpus["manifest"]["messages"]:
        resolution = entry["expected_entity_resolution"]
        expected = bool(
            entry["intent"] == "other_unknown"
            or entry["intent"] in CONSEQUENTIAL
            or (
                resolution["purchase_order"] is not None
                and resolution["purchase_order"] != "MATCHED"
            )
            or resolution["supplier"] == "SUPPLIER_MISMATCH"
        )
        assert entry["expected_requires_review"] is expected, entry["external_message_id"]
