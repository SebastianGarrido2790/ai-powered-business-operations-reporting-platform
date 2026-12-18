"""Offline CLI for the M4 ``004`` ML candidate evaluation.

Governed by:
- SDD 004 FR-ML-14..18; AC-07..AC-10; plan sections 1.7-1.8.
- M4-D04 recorded human gate; M4-D05 threshold; M4-D06 boundary with 005.
- INV-010/INV-014/INV-017: offline only, deterministic, no operational
  side effects, no runtime dependency or automatic artifact persistence.

The command reads declared inputs and prints the canonical Markdown report.
Writing a report file occurs only when ``--report`` is explicitly supplied.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.modules.sourcing.anomaly import load_anomaly_threshold_catalog
from app.modules.sourcing.anomaly_evaluation import (
    EvaluationError,
    IsolationForestModel,
    evaluate,
    load_d04_gate,
    load_evaluation_config,
    load_model_hyperparameters,
    load_synthetic_dataset,
    preflight_evaluability,
    render_report,
)

_ROOT = Path(__file__).resolve().parents[2]


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the offline M4 anomaly evaluation against deterministic baselines."
    )
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=_ROOT / "data" / "synthetic" / "generated",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=_ROOT / "data" / "synthetic" / "manifest.json",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=_ROOT / "config" / "anomaly_evaluation.yaml",
    )
    parser.add_argument(
        "--gate",
        type=Path,
        default=_ROOT
        / "reports"
        / "docs"
        / "phases"
        / "m4"
        / "004-ml-evaluation"
        / "d04_approval.json",
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        default=_ROOT / "config" / "anomaly_thresholds.yaml",
    )
    parser.add_argument(
        "--params",
        type=Path,
        default=_ROOT / "params.yaml",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=None,
        help="Explicitly write the rendered Markdown report to this path.",
    )
    parser.add_argument(
        "--track",
        action="store_true",
        help="Opt in to one local file-backed MLflow run after evaluation.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        config = load_evaluation_config(args.config)
        gate = load_d04_gate(args.gate)
        dataset = load_synthetic_dataset(args.dataset_dir, args.manifest)
        catalog = load_anomaly_threshold_catalog(args.catalog)

        preflights = preflight_evaluability(
            gate_use_cases=gate.approved_use_cases,
            dataset=dataset,
            catalog=catalog,
        )
        any_evaluable = any(preflight.evaluable for preflight in preflights)
        if any_evaluable:
            hyperparameters = load_model_hyperparameters(args.params)
            model = IsolationForestModel()
        else:
            hyperparameters = None
            model = None

        run = evaluate(
            config=config,
            gate_use_cases=gate.approved_use_cases,
            gate_recorded=gate.recorded,
            approval_reference=gate.approval_reference,
            approval_date=gate.approval_date,
            dataset=dataset,
            catalog=catalog,
            model=model,
            hyperparameters=hyperparameters,
        )
        report = render_report(run)
        if args.report is not None:
            try:
                args.report.parent.mkdir(parents=True, exist_ok=True)
                args.report.write_text(report, encoding="utf-8", newline="\n")
            except OSError:
                raise EvaluationError(
                    "Evaluation report could not be written.",
                    code="EVALUATION_REPORT_WRITE_FAILED",
                ) from None
        else:
            print(report)
        if args.track:
            from app.modules.sourcing import anomaly_reproducibility

            try:
                activation = anomaly_reproducibility.determine_tracking_activation(run)
                if not activation.active:
                    print(f"Tracking not activated: {activation.reason} No MLflow run was created.")
                else:
                    request = anomaly_reproducibility.build_tracking_request(run, report)
                    tracker = anomaly_reproducibility.MlflowRunTracker()
                    tracked = tracker.track(request, _ROOT / "mlruns")
                    print(f"MLflow run ID: {tracked.run_id}")
            except anomaly_reproducibility.TrackingError as exc:
                print(f"error: {exc.code}: {exc.message}", file=sys.stderr)
                return 2
        return 0
    except EvaluationError as exc:
        print(f"error: {exc.code}: {exc.message}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
