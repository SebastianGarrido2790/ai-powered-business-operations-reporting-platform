"""Immutable versioned narrative prompt ``narr-v1`` (SDD 004 FR-RN-04)."""

from __future__ import annotations

import json
from typing import Any

PROMPT_VERSION = "narr-v1"

_SYSTEM_INSTRUCTION = (
    "Write a grounded narrative explanation of one validated operational report.\n"
    "You receive a closed fact sheet (JSON). Use ONLY facts listed there: never "
    "calculate, extrapolate, round differently, or invent numbers, dates, entities, "
    "or currencies. Copy numbers exactly as they appear in the fact values.\n"
    "Respond with JSON only matching the provided schema (extra fields forbidden).\n"
    "Structure: sections summary, kpi_highlights, risk_and_anomalies, limitations. "
    "Each claim carries text and fact_refs: the exact fact keys supporting it. "
    "Every number in a claim must come from its fact_refs. If anomaly_context_status "
    "is unavailable, say anomaly data was unavailable for the period — never claim "
    "zero anomalies. You have no tools and no approval authority."
)


def build_system_instruction() -> str:
    """Return the immutable static system instruction for ``narr-v1``."""
    return _SYSTEM_INSTRUCTION


def build_user_data(fact_sheet_payload: dict[str, Any]) -> str:
    """Serialize the closed fact sheet as the delimited data block."""
    rendered = json.dumps(fact_sheet_payload, sort_keys=True, ensure_ascii=False)
    return f"<<<FACT_SHEET_DATA>>>\n{rendered}\n<<<END_FACT_SHEET_DATA>>>"


__all__ = ["PROMPT_VERSION", "build_system_instruction", "build_user_data"]
