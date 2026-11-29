"""KPI contract errors — stable codes and value-free messages.

Governed by:
- INV-017: no new engine, service, or infrastructure.
- No payloads, values, or identifiers beyond the entity type.
"""

from __future__ import annotations


class KpiContractError(RuntimeError):
    """Raised when a caller violates the KPI contract (permanent defect)."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(self.message)
