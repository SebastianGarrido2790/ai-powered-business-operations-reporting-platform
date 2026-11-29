"""Public exports for the sourcing KPI package."""

from .catalog import (
    KPI_BY_CODE,
    KPI_CATALOG_VERSION,
    KPI_DEFINITIONS,
    KpiCode,
    KpiDefinition,
)
from .engine import KPIEngine, engine
from .errors import KpiContractError
from .inputs import (
    DeliveryRow,
    KpiInputsSnapshot,
    PurchaseOrderRow,
    QuoteRow,
    RequisitionRow,
    SupplierRow,
)
from .metrics import KPICalculator, data_quality_summary, evaluate_bundle
from .types import (
    DataQualitySummary,
    KpiBundle,
    KpiResult,
    OperationalRiskSummary,
    Period,
    QualitySnapshot,
    SlaCoverage,
    SlaEvaluation,
)

# The pure calculation entry point; the engine is a thin convenience wrapper.
evaluate = evaluate_bundle

__all__ = [
    "KPI_BY_CODE",
    "KPI_CATALOG_VERSION",
    "KPI_DEFINITIONS",
    "KpiCode",
    "KpiDefinition",
    "KPIEngine",
    "engine",
    "KpiContractError",
    "KpiInputsSnapshot",
    "SupplierRow",
    "RequisitionRow",
    "QuoteRow",
    "PurchaseOrderRow",
    "DeliveryRow",
    "KPICalculator",
    "evaluate",
    "evaluate_bundle",
    "data_quality_summary",
    "DataQualitySummary",
    "KpiBundle",
    "KpiResult",
    "OperationalRiskSummary",
    "Period",
    "QualitySnapshot",
    "SlaCoverage",
    "SlaEvaluation",
]
