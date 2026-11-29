"""Composition engine — pure, deterministic, no I/O.

Governed by:
- INV-010: deterministic testable business rules.
- INV-017: no new engine, service, or infrastructure.
- SDD 002 §5.2: period and cutoff are supplied by the caller, never read from a clock.
"""

from __future__ import annotations

from ..config.slas import SlaCatalog
from .inputs import KpiInputsSnapshot
from .metrics import KPICalculator
from .types import KpiBundle, Period, QualitySnapshot


class KPIEngine:
    """Entry point for SDD 003: evaluate(...) -> KpiBundle."""

    def __init__(self) -> None:
        self._calculator = KPICalculator()

    def evaluate(
        self,
        inputs: KpiInputsSnapshot,
        *,
        period: Period,
        sla_catalog: SlaCatalog,
        quality: QualitySnapshot | None = None,
    ) -> KpiBundle:
        return self._calculator.evaluate(
            inputs,
            period=period,
            sla_catalog=sla_catalog,
            quality=quality,
        )


# Convenience singleton for simple callers.
engine = KPIEngine()
