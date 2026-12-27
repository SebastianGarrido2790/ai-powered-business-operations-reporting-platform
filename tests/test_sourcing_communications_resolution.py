"""Pure resolution/routing tests for communications (SDD 003 FR-CI-04..06)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from app.modules.sourcing.communications.resolution import (
    resolve_entities,
    validation_checks,
    verify_evidence_spans,
)
from app.modules.sourcing.communications.routing import RoutingPolicy, load_routing_policy
from app.modules.sourcing.communications.schemas import CommunicationExtractionOutput
from app.modules.sourcing.validation.normalize import normalize_supplier_key

CONFIG = Path(__file__).resolve().parent.parent / "config" / "sourcing" / "ai_routing.yaml"


class FakeLookup:
    def __init__(self) -> None:
        self.po_suppliers = {"SYN-PO-0001": "synthetic supplier 01"}
        self.quotes = {"SYN-QTN-0001"}
        self.reqs = {"SYN-REQ-0001"}
        self.dels = {"SYN-DLV-0001"}
        self.suppliers = {"synthetic supplier 01", "synthetic supplier 02"}

    def purchase_order_supplier_keys(self, po_number: str) -> list[str]:
        key = self.po_suppliers.get(po_number)
        return [key] if key else []

    def quote_exists(self, quote_number: str) -> bool:
        return quote_number in self.quotes

    def requisition_exists(self, requisition_number: str) -> bool:
        return requisition_number in self.reqs

    def delivery_exists(self, delivery_number: str) -> bool:
        return delivery_number in self.dels

    def supplier_keys_for_name(self, supplier_name: str) -> list[str]:
        key = normalize_supplier_key(supplier_name)
        return [key] if key in self.suppliers else []


@pytest.fixture(scope="module")
def policy() -> RoutingPolicy:
    return load_routing_policy(CONFIG)


def _output(**overrides: object) -> CommunicationExtractionOutput:
    values: dict[str, object] = {
        "intent": "shipment_update",
        "referenced_po_numbers": ["SYN-PO-0001"],
        "mentioned_supplier_name": "Synthetic Supplier 01",
    }
    values.update(overrides)
    return CommunicationExtractionOutput(**values)  # type: ignore[arg-type]


def test_matched_resolution(policy: RoutingPolicy) -> None:
    resolution = resolve_entities(
        _output(), lookup=FakeLookup(), po_requiring_intents=policy.po_requiring_intents
    )
    assert resolution["purchase_order"] == "MATCHED"
    assert resolution["supplier"] == "MATCHED"


def test_unresolved_missing_ambiguous_mismatch(policy: RoutingPolicy) -> None:
    lookup = FakeLookup()
    unresolved = resolve_entities(
        _output(referenced_po_numbers=["SYN-PO-9999"]),
        lookup=lookup,
        po_requiring_intents=policy.po_requiring_intents,
    )
    assert unresolved["purchase_order"] == "UNRESOLVED"

    missing = resolve_entities(
        _output(referenced_po_numbers=[]),
        lookup=lookup,
        po_requiring_intents=policy.po_requiring_intents,
    )
    assert missing["purchase_order"] == "MISSING_REFERENCE"

    ambiguous = resolve_entities(
        _output(referenced_po_numbers=["SYN-PO-0001", "SYN-PO-0002"]),
        lookup=FakeLookup(),
        po_requiring_intents=policy.po_requiring_intents,
    )
    lookup.po_suppliers["SYN-PO-0002"] = "synthetic supplier 02"
    ambiguous = resolve_entities(
        _output(referenced_po_numbers=["SYN-PO-0001", "SYN-PO-0002"]),
        lookup=lookup,
        po_requiring_intents=policy.po_requiring_intents,
    )
    assert ambiguous["purchase_order"] == "AMBIGUOUS"

    mismatch = resolve_entities(
        _output(mentioned_supplier_name="Synthetic Supplier 02"),
        lookup=FakeLookup(),
        po_requiring_intents=policy.po_requiring_intents,
    )
    assert mismatch["supplier"] == "SUPPLIER_MISMATCH"


def test_evidence_span_verification_whitespace_only() -> None:
    result = verify_evidence_spans("Hello   world\nfrom supplier", ["Hello world", "missing"])
    assert result["evidence_spans_verified"] is False
    assert result["unverified_span_count"] == 1


def test_composite_routing_rules(policy: RoutingPolicy) -> None:
    clean = policy.route(
        intent="shipment_update",
        entity_resolution={"purchase_order": "MATCHED", "supplier": "MATCHED"},
        validation_checks={"passed": True},
        advisory_confidence=Decimal("0.95"),
    )
    assert clean == (False, [])

    cases = [
        ("other_unknown", {"purchase_order": "MATCHED"}, {"passed": True}, Decimal("0.95")),
        ("delivery_delay", {"purchase_order": "MATCHED"}, {"passed": True}, Decimal("0.95")),
        (
            "shipment_update",
            {"purchase_order": "UNRESOLVED"},
            {"passed": True},
            Decimal("0.95"),
        ),
        ("shipment_update", {"purchase_order": "MATCHED"}, {"passed": False}, Decimal("0.95")),
        (
            "shipment_update",
            {"purchase_order": "MATCHED"},
            {"passed": True},
            Decimal("0.50"),
        ),
    ]
    for intent, resolution, checks, confidence in cases:
        requires, reasons = policy.route(
            intent=intent,
            entity_resolution=resolution,
            validation_checks=checks,
            advisory_confidence=confidence,
        )
        assert requires is True and reasons, (intent, resolution, checks, confidence)


def test_routing_policy_loads_and_hashes() -> None:
    loaded = load_routing_policy(CONFIG)
    assert loaded.config_hash.startswith("sha256:")
    assert loaded.threshold == Decimal("0.80")


def test_validation_checks_fail_on_unverified_span() -> None:
    output = _output(evidence_spans=["not in body"])
    checks = validation_checks(output, body="real body", entity_resolution={}, lookup=None)
    assert checks["passed"] is False
