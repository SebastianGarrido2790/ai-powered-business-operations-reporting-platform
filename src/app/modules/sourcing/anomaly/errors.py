"""Anomaly contract errors — stable codes and value-free messages.

Governed by:
- FR-BL-02, FR-BL-21; AC-10.
- No raw values, file paths, or stack traces in messages.
"""

from __future__ import annotations


class AnomalyContractError(RuntimeError):
    """Raised when a caller violates the anomaly engine contract."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(self.message)
