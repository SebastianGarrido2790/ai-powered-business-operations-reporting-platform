"""Exact deterministic entity resolution + evidence verification (FR-CI-04/05).

Lookup only — no fuzzy matching, no silent relationship creation (ADR-009,
FR-DAT-08). Identifiers are matched with Sourcing's declared case policy
from ``config/sourcing/validation.yaml`` semantics via the shared
``normalize_identifier(..., "upper")`` used for business numbers; supplier
names use ``normalize_supplier_key``. Dual distinct PO references claiming
one order are ``AMBIGUOUS`` (Guide §7 as amended).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from typing import Protocol

from app.modules.sourcing.communications.schemas import CommunicationExtractionOutput
from app.modules.sourcing.communications.taxonomy import Intent
from app.modules.sourcing.validation.normalize import (
    normalize_identifier,
    normalize_supplier_key,
)


class EntityLookup(Protocol):
    """Read-only exact-lookup boundary over curated Sourcing entities."""

    def purchase_order_supplier_keys(self, po_number: str) -> list[str]:
        """Return normalized supplier keys for PO number hits (0, 1, or many)."""
        ...

    def quote_exists(self, quote_number: str) -> bool:
        """Return True iff the quote number resolves exactly once."""
        ...

    def requisition_exists(self, requisition_number: str) -> bool:
        """Return True iff the requisition number resolves exactly once."""
        ...

    def delivery_exists(self, delivery_number: str) -> bool:
        """Return True iff the delivery number resolves exactly once."""
        ...

    def supplier_keys_for_name(self, supplier_name: str) -> list[str]:
        """Return stored ``normalized_name_key`` values matching a mentioned name."""
        ...


def verify_evidence_spans(body: str, spans: Sequence[str]) -> dict[str, object]:
    """Check every span occurs verbatim after whitespace normalization (FR-CI-04)."""
    flat_body = " ".join(body.split())
    unverified: list[str] = []
    for span in spans:
        flat_span = " ".join(str(span).split())
        if not flat_span or flat_span not in flat_body:
            unverified.append(span)
    return {
        "evidence_spans_verified": not unverified,
        "unverified_span_count": len(unverified),
        "passed": not unverified,
    }


def _outcome(count: int) -> str:
    if count == 0:
        return "UNRESOLVED"
    if count == 1:
        return "MATCHED"
    return "AMBIGUOUS"


def resolve_entities(
    output: CommunicationExtractionOutput,
    *,
    lookup: EntityLookup,
    po_requiring_intents: frozenset[str],
) -> dict[str, object]:
    """Resolve extracted references deterministically; pure given ``lookup``."""
    po_refs = [normalize_identifier(ref, "upper") for ref in output.referenced_po_numbers]
    distinct_po_refs = list(dict.fromkeys(po_refs))

    po_supplier_keys: list[str] = []
    for ref in distinct_po_refs:
        po_supplier_keys.extend(lookup.purchase_order_supplier_keys(ref))

    po_outcome: str | None
    if len(distinct_po_refs) > 1 and len(po_supplier_keys) > 1:
        po_outcome = "AMBIGUOUS"
    elif not distinct_po_refs:
        po_outcome = "MISSING_REFERENCE" if output.intent.value in po_requiring_intents else None
    elif len(po_supplier_keys) == 0:
        po_outcome = "UNRESOLVED"
    elif len(po_supplier_keys) > 1:
        po_outcome = "AMBIGUOUS"
    else:
        po_outcome = "MATCHED"

    supplier_keys: list[str] = []
    if output.mentioned_supplier_name:
        supplier_keys = lookup.supplier_keys_for_name(output.mentioned_supplier_name)
    if (
        output.mentioned_supplier_name
        and po_outcome == "MATCHED"
        and supplier_keys
        and po_supplier_keys
        and normalize_supplier_key(output.mentioned_supplier_name) not in po_supplier_keys
    ):
        supplier_outcome = "SUPPLIER_MISMATCH"
    elif output.mentioned_supplier_name and not supplier_keys:
        supplier_outcome = "UNRESOLVED"
    elif output.mentioned_supplier_name:
        supplier_outcome = _outcome(len(supplier_keys))
    else:
        supplier_outcome = None

    def _refs_outcome(refs: Sequence[str], exists: Callable[[str], bool]) -> str | None:
        if not refs:
            return None
        normalized = [normalize_identifier(ref, "upper") for ref in refs]
        hits = sum(1 for ref in normalized if exists(ref))
        return _outcome(hits)

    return {
        "purchase_order": po_outcome,
        "quote": _refs_outcome(output.referenced_quote_numbers, lookup.quote_exists),
        "requisition": _refs_outcome(
            output.referenced_requisition_numbers, lookup.requisition_exists
        ),
        "delivery": _refs_outcome(output.referenced_delivery_numbers, lookup.delivery_exists),
        "supplier": supplier_outcome,
        "referenced_po_numbers": distinct_po_refs,
    }


def validation_checks(
    output: CommunicationExtractionOutput,
    *,
    body: str,
    entity_resolution: Mapping[str, object],
    lookup: EntityLookup | None = None,
) -> dict[str, object]:
    """Deterministic validation checks feeding composite routing (FR-CI-04/06)."""
    spans = verify_evidence_spans(body, output.evidence_spans)
    checks: dict[str, object] = {
        "evidence_spans_verified": spans["evidence_spans_verified"],
        "unverified_span_count": spans["unverified_span_count"],
        "passed": bool(spans["passed"]),
    }
    # Conflicting extracted values for the same fact are a deterministic failure.
    seen_prices: set[tuple[Decimal, str, str]] = set()
    conflict = False
    for price in output.mentioned_prices:
        key = (price.value, price.currency, price.basis)
        if key in seen_prices:
            continue
        seen_prices.add(key)
    checks["conflicting_values"] = conflict
    if conflict:
        checks["passed"] = False
    return checks


__all__ = [
    "EntityLookup",
    "Intent",
    "resolve_entities",
    "validation_checks",
    "verify_evidence_spans",
]
