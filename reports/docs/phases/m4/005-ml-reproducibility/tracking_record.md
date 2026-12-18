# 005 — ML Experiment Tracking and Reproducibility Tracking Record

**Date:** 2026-12-17  
**Status:** **Activated and tracked** — `004` evaluated all D-04-approved use cases; one local file-backed MLflow run was recorded.  
**Governing artifacts:** [`spec.md`](spec.md), [`plan.md`](plan.md), [`tasks.md`](tasks.md) (approved 2026-12-15); M4-D06 (MLflow only, DVC deferred); M4-D05/D-05.1; M4-D04 gate.  
**Evaluation evidence:** [`../004-ml-evaluation/evaluation_report.md`](../004-ml-evaluation/evaluation_report.md), [`../004-ml-evaluation/d04_approval.json`](../004-ml-evaluation/d04_approval.json), [`../verification/004_ml_evaluation_verification.md`](../verification/004_ml_evaluation_verification.md).

## 1. Activation State

| Field | Value |
|---|---|
| Activation condition | `004` evaluated at least one D-04-approved use case |
| D-04 gate reference | `owner-decision-2026-12-17-d04` |
| Gate approval date | 2026-12-17 |
| Approved use cases | `price_deviation`, `lead_time`, `response_time` |
| Evaluated in tracked run | All three approved use cases |
| Tracked run outcome | Run `FINISHED`; all three outcomes `DOES_NOT_CLEAR_THRESHOLD` |

`005` activates for tracked evidence only. `CLEARS_THRESHOLD` would still not authorize
operational ML integration, and none of the outcomes cleared the threshold.

## 2. Tracked Run Reference

| Field | Value |
|---|---|
| MLflow run ID | `384f6c70160044c6af6cc68be2a6fbf1` |
| MLflow experiment | `sourcing-anomaly-evaluation` (experiment ID `399086846535624172`) |
| Local file store | `mlruns/` at repository root (Git-ignored; override path is not committed) |
| Run artifact URI | `mlruns/399086846535624172/384f6c70160044c6af6cc68be2a6fbf1/artifacts` |
| MLflow version | 3.18.2, installed only through optional `ml` extra in local `.venv` |
| Tracked command | `python evaluation/ml/evaluate_anomalies.py --config config/anomaly_evaluation.yaml --gate reports/docs/phases/m4/004-ml-evaluation/d04_approval.json --catalog config/anomaly_thresholds.yaml --params params.yaml --dataset-dir data/synthetic/generated --manifest data/synthetic/manifest.json --report reports/docs/phases/m4/004-ml-evaluation/evaluation_report.md --track` |
| Command result | Exit 0; printed `MLflow run ID: 384f6c70160044c6af6cc68be2a6fbf1` |
| Report integrity | `evaluation_report.md` SHA-256 unchanged before/after tracking: `D3CEBFAABB4DC482E159A3DEAA2B16ECF3FDA2F4443EE3787D3B16F5CBD8730F` |

The local `mlruns/` store is development evidence, not an authoritative business record.
No tracking server, remote artifact store, database tracking backend, or external endpoint
was configured. MLflow 3.18.2 requires the local file-store opt-out flag; the adapter sets
`MLFLOW_ALLOW_FILE_STORE=true` internally for its local-file-only path.

## 3. Logged Parameters and Provenance

- **Evaluation configuration:** `evaluation.version=1.0.0`,
  `evaluation.feature_contract_version=1.0.0`, `evaluation.seed=20261217`.
- **Gate:** `gate.reference=owner-decision-2026-12-17-d04`,
  `gate.approval_date=2026-12-17`,
  `gate.approved_use_cases=price_deviation,lead_time,response_time`.
- **Dataset/manifest:** `dataset.id=synthetic-m4-reference`,
  `dataset.manifest_parameters_hash=sha256:8fe19f9483bc101b45066011756619c0ab8c2cca1c44e05ccbb980b45174ef50`.
- **Baseline:** `baseline.detection_version=1.0.0+1.0.0+fd5909d02ee7`.
- **Candidate model:** `model.name=isolation_forest`,
  `model.hyperparameters.n_estimators=100`,
  `model.hyperparameters.contamination=auto` (read read-only from canonical `params.yaml`).
- **Tracking tags:** `feature=005-ml-reproducibility`, `tracking.store=local-file`,
  `tracking.activation=evaluated-approved-use-cases`, plus synthetic-data/no-operational-
  integration limitation tags.

## 4. Logged Per-Use-Case Evidence

Each approved use case records outcome, gate status, evaluated period and month count,
matched count, exclusion counts (`INSUFFICIENT_DATA` / ineligible), baseline and candidate
confusion counts and precision/recall/F1 with `defined`/`undefined` status tags, threshold
check flags, and threshold F1 uplift (when defined). Metrics that are undefined are omitted
from numeric metrics rather than fabricated. The tracked run contains 57 numeric metrics
and corresponding per-use-case tags.

| Use case | Outcome | Evaluated period | Matched | Baseline P/R/F1 | Candidate P/R/F1 | F1 uplift |
|---|---|---|---|---|---|---|
| `price_deviation` | `DOES_NOT_CLEAR_THRESHOLD` | 2026-06-01 to 2026-11-01 (6 months) | 67 | 1.0000 / 0.7778 / 0.8750 | 0.3000 / 1.0000 / 0.4615 | -0.4135 |
| `lead_time` | `DOES_NOT_CLEAR_THRESHOLD` | 2026-06-01 to 2026-11-01 (6 months) | 141 | 0.8571 / 0.4615 / 0.6000 | 0.2708 / 1.0000 / 0.4262 | -0.1738 |
| `response_time` | `DOES_NOT_CLEAR_THRESHOLD` | 2026-06-01 to 2026-11-01 (6 months) | 194 | 1.0000 / 0.5882 / 0.7407 | 0.2833 / 1.0000 / 0.4416 | -0.2992 |

Detailed counts, threshold checks, and exclusions are in the committed
[`evaluation_report.md`](../004-ml-evaluation/evaluation_report.md).

## 5. Report Artifact and Absent Content

- Logged artifact: `evaluation_report.md` under the run's artifact directory; verified
  readable and identical to the committed report.
- Explicitly absent: model binaries, registered models/model versions, model-lifecycle
  stages, secrets/credentials, real supplier data, operational identifiers, database
  writes, signals, jobs, or API changes. No `models/` directory exists in the local store.
- DVC was not initialized, configured, or executed; `dvc.yaml` and existing DVC scaffolding
  remain unchanged and unused. DVC remains deferred per M4-D06.

## 6. Limitations and Residual Risks

- Synthetic reference data only; metrics are point estimates and do not establish
  production performance.
- Local file-backed MLflow storage is development evidence only; it is Git-ignored and not
  shared or backed up.
- All three outcomes are `DOES_NOT_CLEAR_THRESHOLD`; deterministic baselines remain the
  operational output and no ML integration is authorized or implemented.
- Tracking does not alter `004` calculations, metrics, verdicts, or report content; tracked
  and untracked runs produce the same substantive evaluation report.
