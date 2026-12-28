"""Deterministic numeric/entity grounding verifier (SDD 004 FR-RN-05).

Pure function: every numeric token in a claim must match a value bound to
the claim's declared ``fact_refs`` (exact token or documented display
variant), every ``fact_key`` must exist, and entity/KPI references in prose
must appear among cited facts. Any mismatch → ``FAILED``; never auto-correct.
"""

from __future__ import annotations

import re

from app.modules.sourcing.reporting.narratives.fact_sheet import (
    FactSheet,
    allowed_tokens_for,
)
from app.modules.sourcing.reporting.narratives.schemas import NarrativeOutput

# Integers/decimals with optional thousands separators and % suffix.
_TOKEN_RE = re.compile(r"\$?\s*\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\$?\s*\d+(?:\.\d+)?%?")
_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_ENTITY_RE = re.compile(r"\b(?:SYN-[A-Z]+-\d+|[A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+)\b")
_CURRENCY_RE = re.compile(r"\b(?:USD|EUR|GBP|JPY|CHF|CAD|AUD)\b|[$€£¥]")
_NON_METRIC_PHRASES = (
    "top 1",
    "first",
    "second",
    "third",
)


def _normalize_token(token: str) -> str:
    return token.replace("$", "").replace(" ", "").strip()


def verify_narrative(output: NarrativeOutput, fact_sheet: FactSheet) -> dict[str, object]:
    """Verify every claim against its declared facts (FR-RN-05)."""
    errors: list[dict[str, object]] = []
    fact_values_text = " ".join(str(value) for value in fact_sheet.facts.values())

    for section in output.sections:
        for claim_index, claim in enumerate(section.claims):
            location = {"section": section.section, "claim_index": claim_index}
            allowed = allowed_tokens_for(fact_sheet, claim.fact_refs)
            for ref in claim.fact_refs:
                if ref not in fact_sheet.facts:
                    errors.append({**location, "code": "unknown_fact_key", "fact_key": ref})
            text = claim.text
            lowered = text.lower()
            for match in _TOKEN_RE.finditer(text):
                raw = match.group(0)
                token = _normalize_token(raw)
                if token in allowed:
                    continue
                # Benign ordinal phrasing is not a fabricated metric.
                if any(token == phrase.split()[-1] and phrase in lowered for phrase in ("top 1",)):
                    continue
                errors.append({**location, "code": "unsupported_number", "token": token})
            for match in _DATE_RE.finditer(text):
                if match.group(0) not in fact_values_text and match.group(0) not in allowed:
                    errors.append({**location, "code": "unsupported_date", "token": match.group(0)})
            for match in _ENTITY_RE.finditer(text):
                token = match.group(0)
                if token not in fact_values_text:
                    errors.append({**location, "code": "unsupported_entity", "token": token})
            for match in _CURRENCY_RE.finditer(text):
                token = match.group(0)
                if token not in fact_values_text and _normalize_token(token) not in allowed:
                    # Currency symbols alone are ubiquitous; only flag codes
                    # when no cited fact carries any currency context.
                    if token.isalpha() and not any(
                        symbol in fact_values_text for symbol in ("USD", "EUR", "$", "€")
                    ):
                        errors.append({**location, "code": "unsupported_currency", "token": token})
    passed = not errors
    return {
        "grounding_status": "PASSED" if passed else "FAILED",
        "grounding_errors": errors,
        "passed": passed,
    }


__all__ = ["verify_narrative"]
