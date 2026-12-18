"""Deterministic Markdown report renderer for offline evaluation results.

Governed by:
- SDD 004 FR-ML-14, FR-ML-15, FR-ML-16, FR-ML-18; AC-07, AC-08.
- M4-D05 threshold and M4-D06 boundary: report is evidence for a separate
  human decision; clearing a synthetic-data threshold never authorizes
  operational ML integration.
- INV-014: byte-identical output for identical result envelopes.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .types import (
    EvaluationProvenance,
    EvaluationResult,
    EvaluationRun,
    MethodResult,
    MetricSet,
)

_DISPLAY_QUANTUM = Decimal("0.0001")


def render_report(run: EvaluationRun) -> str:
    """Render a deterministic Markdown report for ``run``."""
    lines: list[str] = [
        "# 004 — ML Candidate Evaluation Report",
        "",
        "**Feature:** M4 Stage 4 — `004-ml-evaluation`",
        "**Governing decisions:** M4-D04 recorded human gate; M4-D05 improvement "
        "threshold; M4-D06 boundary with `005`.",
        "",
        "> **Synthetic-data limitation.** This evaluation uses only the committed "
        "synthetic dataset and its manifest labels. Distributions and separation "
        "are synthetic and do not transfer to production supplier behaviour.",
        "",
        "> **No operational integration.** No ML signals, inference path, schema, "
        "API, worker, job, or automated business action is introduced. The "
        "deterministic baseline remains the operational output; clearing a "
        "synthetic-data threshold is not evidence of production performance and "
        "does not authorize integration.",
        "",
        "## Gate decision",
        "",
        f"- **D-04 record present:** {'yes' if run.gate.recorded else 'no'}",
        f"- **Approval reference:** {run.gate.approval_reference or 'not recorded'}",
        f"- **Approval date:** {_format_date(run.gate.approval_date)}",
        "- **Approved use cases:** "
        + (
            ", ".join(f"`{use_case.value}`" for use_case in run.gate.approved_use_cases)
            if run.gate.approved_use_cases
            else "none"
        ),
        "",
    ]

    if not run.results:
        lines.extend(
            [
                "## Deterministic-only closure",
                "",
                "No use case is approved by the recorded D-04 decision, so no "
                "candidate model was trained or scored and no evaluation metrics "
                "are reported. Deterministic baselines remain the operational "
                "output.",
                "",
            ]
        )

    lines.extend(_provenance_section(run.provenance))

    if run.results:
        lines.extend(["## Per-use-case results", ""])
        for result in run.results:
            lines.extend(_render_result(result))

    lines.extend(
        [
            "## Limitations and residual risks",
            "",
            "- Synthetic reference data only; absolute detection performance does "
            "not establish production performance.",
            "- Metrics are deterministic point estimates on the matched labelled "
            "synthetic set; no confidence interval is reported.",
            "- Candidate model hyperparameters are read read-only from canonical "
            "`params.yaml`; evaluation labels were used only for scoring and never "
            "for fitting or feature construction.",
            "- `CLEARS_THRESHOLD` means only that a separate human decision may "
            "consider the candidate for integration; it does not activate ML.",
            "- MLflow/DVC tooling and operational integration are outside this feature boundary.",
            "",
        ]
    )
    return "\n".join(lines)


def _provenance_section(provenance: EvaluationProvenance) -> list[str]:
    if provenance.hyperparameters is None:
        hyperparameters = "not loaded (no candidate training/scoring)"
    else:
        hyperparameters = (
            f"`isolation_forest.n_estimators={provenance.hyperparameters.n_estimators}`, "
            f"`isolation_forest.contamination={provenance.hyperparameters.contamination}`"
        )
    return [
        "## Run provenance",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Dataset id | `{provenance.dataset_id}` |",
        f"| Manifest parameters hash | `{provenance.manifest_parameters_hash}` |",
        f"| Evaluation version | `{provenance.evaluation_version}` |",
        f"| Feature contract version | `{provenance.feature_contract_version}` |",
        f"| Random seed | `{provenance.seed}` |",
        f"| Baseline detection version | `{provenance.baseline_detection_version}` |",
        f"| Candidate model | `{provenance.model_name}` |",
        f"| Candidate hyperparameters | {hyperparameters} |",
        "",
    ]


def _render_result(result: EvaluationResult) -> list[str]:
    lines: list[str] = [
        f"### `{result.use_case.value}`",
        "",
        f"- **Gate status:** {result.approval_status}",
        f"- **Outcome:** `{result.outcome.value}`",
        f"- **Evaluated periods:** {_format_period(result)}",
        f"- **Matched set:** {result.matched_count}",
        f"- **Exclusions:** `INSUFFICIENT_DATA` = {result.exclusions.insufficient_data}; "
        f"ineligible/unmeasurable/unlinked = {result.exclusions.ineligible}",
    ]
    if result.reason is not None:
        lines.append(f"- **Reason:** {result.reason}")
    lines.extend(
        [
            f"- **Threshold comparison:** precision ≥ baseline: "
            f"{_passthrough(result.threshold_check.precision_at_least_baseline)}; "
            f"recall ≥ baseline: "
            f"{_passthrough(result.threshold_check.recall_at_least_baseline)}; "
            f"F1 uplift ≥ 0.05 (5 pp): "
            f"{_passthrough(result.threshold_check.f1_uplift_at_least_5pp)} "
            f"(uplift: {_format_optional_decimal(result.threshold_check.f1_uplift)})",
            f"- **Baseline (deterministic):** {_render_method(result.baseline)}",
            f"- **Candidate (`{result.provenance.model_name}`):** "
            f"{_render_method(result.candidate)}",
            f"- **Provenance:** dataset `{result.provenance.dataset_id}`; manifest "
            f"`{result.provenance.manifest_parameters_hash}`; evaluation "
            f"`{result.provenance.evaluation_version}`; feature contract "
            f"`{result.provenance.feature_contract_version}`; seed "
            f"`{result.provenance.seed}`; baseline "
            f"`{result.provenance.baseline_detection_version}`; candidate "
            f"hyperparameters {_format_result_hyperparameters(result)}",
            "",
        ]
    )
    return lines


def _format_period(result: EvaluationResult) -> str:
    if result.evaluated_period_start is None or result.evaluated_period_end is None:
        return f"none ({result.evaluated_month_count} months)"
    return (
        f"{_format_date(result.evaluated_period_start)} to "
        f"{_format_date(result.evaluated_period_end)} "
        f"({result.evaluated_month_count} months)"
    )


def _render_method(method: MethodResult) -> str:
    counts = method.counts
    metrics = method.metrics
    return (
        f"TP={counts.true_positive}, FP={counts.false_positive}, "
        f"FN={counts.false_negative}, TN={counts.true_negative}; "
        f"precision={_format_metric(metrics, 'precision')}, "
        f"recall={_format_metric(metrics, 'recall')}, "
        f"F1={_format_metric(metrics, 'f1')}"
    )


def _format_metric(metrics: MetricSet, name: str) -> str:
    value = getattr(metrics, name)
    return _format_optional_decimal(value)


def _format_optional_decimal(value: Decimal | None) -> str:
    if value is None:
        return "undefined"
    rounded = value.quantize(_DISPLAY_QUANTUM, rounding=ROUND_HALF_UP)
    return f"{rounded}"


def _format_date(value: date | None) -> str:
    return "not recorded" if value is None else value.isoformat()


def _passthrough(value: bool) -> str:
    return "pass" if value else "fail"


def _format_result_hyperparameters(result: EvaluationResult) -> str:
    hyperparameters = result.provenance.hyperparameters
    if hyperparameters is None:
        return "not loaded"
    return (
        f"`n_estimators={hyperparameters.n_estimators}`, "
        f"`contamination={hyperparameters.contamination}`"
    )


__all__ = ["render_report"]
