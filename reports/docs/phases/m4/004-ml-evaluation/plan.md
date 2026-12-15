# 004 — ML Candidate Evaluation Against Deterministic Baselines: Plan

**Status:** Approved — feature plan approved by the project owner 2026-12-15; implementation not yet authorized  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-15) · [`tasks.md`](tasks.md)  
**Phase stage:** Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D04 (approved — Batch 2), M4-D05/D-05.1 (approved — Batch 3), M4-D06 boundary (approved — Batch 3)  
**Governing requirements:** PRD §8.1, §8.4, §10.3, MVP-12, FR-EXC-09; ADR-009, ADR-012, ADR-014; INV-003, INV-010, INV-011, INV-012, INV-014, INV-017

---

## 1. Implementation Approach

### 1.1 Change map

| Area | Artifact | Change |
|---|---|---|
| D-04 gate record | `reports/docs/phases/m4/004-ml-evaluation/d04_approval.json` (human-owned, created when decision exists) | Machine-readable record of human-approved use cases + approval reference/date |
| Evaluation configuration | `config/anomaly_evaluation.yaml` (new) | Versioned offline run configuration: seed, evaluation version, feature-contract version; Isolation Forest hyperparameters read read-only from canonical `params.yaml` (D-05.1/D-06, `005` boundary) |
| Domain types | `src/app/modules/sourcing/anomaly_evaluation/types.py` (new) | Immutable enums/records for outcomes, metrics, confusion counts, per-use-case results |
| Config + gate loader | `src/app/modules/sourcing/anomaly_evaluation/config.py` (new) | Atomic validation of config and D-04 gate record; fail-closed sanitized errors |
| Dataset/labels adapter | `src/app/modules/sourcing/anomaly_evaluation/dataset.py` (new) | Read generated CSVs + committed manifest; map eligible rows to `002` observations, stable manifest keys, and exclusion counts; read-only, no DB |
| Baseline adapter | `src/app/modules/sourcing/anomaly_evaluation/baseline.py` (new) | Invoke existing `002` engine for each detection month/window; map classifications; no rule duplication |
| Candidate model adapter | `src/app/modules/sourcing/anomaly_evaluation/model.py` (new) | `CandidateModel` protocol + Isolation Forest adapter using lazy import of optional `ml` extra; fit/predict only, no label access, no artifact writes |
| Metrics/threshold | `src/app/modules/sourcing/anomaly_evaluation/metrics.py` (new) | Matched-set confusion counts, precision/recall/F1, undefined handling, exact D-05 threshold verdicts |
| Evaluator | `src/app/modules/sourcing/anomaly_evaluation/evaluator.py` (new) | Gate enforcement, rolling detection-month loop, per-use-case orchestration, result envelopes |
| Report renderer | `src/app/modules/sourcing/anomaly_evaluation/report.py` (new) | Deterministic Markdown report from result envelopes with required §4 fields and synthetic-data caveat |
| Offline entrypoint | `evaluation/ml/evaluate_anomalies.py` (new) | Thin CLI wrapper; prints/writes canonical result only when explicitly requested; no operational side effects |
| Package export | `src/app/modules/sourcing/anomaly_evaluation/__init__.py` (new) | Public evaluation exports only |
| Tests | `tests/test_sourcing_anomaly_evaluation_config.py`, `tests/test_sourcing_anomaly_evaluation_dataset.py`, `tests/test_sourcing_anomaly_evaluation_metrics.py`, `tests/test_sourcing_anomaly_evaluation_protocol.py` (new) | Gate/config, dataset/eligibility, metrics/threshold, protocol/determinism/no-side-effects; optional sklearn adapter test |
| Evaluation report | `reports/docs/phases/m4/004-ml-evaluation/evaluation_report.md` (new) | Committed per-use-case report or deterministic-only closure report |
| Evidence | `reports/docs/phases/m4/verification/004_ml_evaluation_verification.md` (new) | Commands, results, skips, residual risks |

**No changes to** `src` runtime API/worker wiring, module registration, migrations/tables, `001` generator/manifest, `002` engine/catalog, `003` persistence/API/view, KPI/SLA/analytics/report/ingestion behavior, MLflow/DVC setup, or `params.yaml` (consumed read-only, never modified).

### 1.2 Component responsibilities

| Component | Responsibility | Must not do |
|---|---|---|
| Gate/config loader | Validate approved use-case set, config values, canonical `params.yaml` hyperparameters, seed, feature/version identifiers | Infer approval from assessment; use defaults for malformed config or parameters; expose raw values in diagnostics |
| Dataset adapter | Load committed synthetic CSV/manifest, build eligible `002` observations with source keys and exclusion counts | Write curated/operational tables; use labels as model features; fabricate missing values |
| Baseline adapter | Obtain deterministic classifications from `002` per detection month | Re-implement metrics, thresholds, baselines, or fallback rules |
| Model adapter | Fit one Isolation Forest per approved use case/window on label-free eligible features and predict anomalies | Read ground-truth labels; train on detection-month records; alter runtime dependencies; write model artifacts |
| Metrics | Compute confusion counts, precision/recall/F1, and D-05 verdict from matched records | Round before threshold comparison; treat undefined metric as passing |
| Evaluator/report | Enforce gate, coordinate rolling protocol, assemble provenance, render deterministic report | Call external services, submit jobs, write DB, or integrate signals |

### 1.3 Gate and configuration contract

- `d04_approval.json` is human-owned and records at least `approval_reference`, `approval_date`, and `approved_use_cases` (subset of `price_deviation`, `lead_time`, `response_time`).
- If the gate record is absent or its approved list is empty, the evaluator performs no training/scoring and emits the deterministic-only closure report (FR-ML-01/02).
- If the gate record exists but is malformed, has no approval reference/date, or names an unknown use case, the run fails closed with a sanitized error.
- `config/anomaly_evaluation.yaml` follows the Sourcing catalog pattern: `version`, `evaluation_version`, `feature_contract_version`, and `seed`; decimal/string/integer validation rejects booleans, floats where strings are expected, unknown keys, missing values, and unsupported versions atomically. No silent defaults.
- Isolation Forest hyperparameters are read read-only from canonical `params.yaml` under the `005` contract (D-05.1/D-06) and validated before fitting; `004` does not write `params.yaml` or maintain duplicate hyperparameter values.
- `005-ml-reproducibility` owns the `params.yaml` contract/population and MLflow tracking; `004` consumes `params.yaml` read-only and does not add MLflow or DVC usage.

### 1.4 Dataset, labels, and eligibility contract

- Inputs: generated synthetic CSVs under the `001` generated location and the committed `data/synthetic/manifest.json`. No database, API, or network is used.
- Dataset adapter builds an in-memory curated snapshot using existing `kpi.inputs` row types and applies the same M3 eligibility semantics used by `002`/`003` extraction for each use case:
  - price deviation: non-cancelled eligible PO linked to exactly one confirmed eligible same-currency quote with present amounts and non-zero quote amount;
  - lead time: eligible confirmed delivery linked to PO with committed/ordered dates and computable lead time;
  - response time: eligible confirmed quote linked to requisition with computable response days.
- Each eligible observation carries the `002` observation fields plus the stable manifest business key (`use_case`, `entity`, `key`) and source provenance.
- Manifest anomalies are indexed by `(use_case, entity, key)`; an anomaly key that does not match an eligible record, or duplicate/conflicting labels, fails the run. Eligible records absent from the anomaly list are negatives; labels never enter model features or fitting.
- Exclusion counts are tracked per use case for: deterministic `INSUFFICIENT_DATA` results, and records excluded as ineligible/unmeasurable/unlinked/invalid. Records whose required inputs are missing remain ineligible, never defaulted.

### 1.5 Rolling evaluation protocol

- Detection months are all calendar months in the synthetic history that have a full trailing 12 calendar months under the `002` window rule and at least one eligible candidate record for the approved use case. Evaluation months are derived from the dataset; no wall-clock time is read.
- For each detection month:
  1. Extract eligible observations for the trailing 12-month window plus the detection month.
  2. Obtain deterministic classifications by invoking the `002` engine with the loaded threshold catalog; never re-implement rules.
  3. Build the matched candidate set: eligible detection-month records with manifest label status and deterministic classification `ANOMALY` or `NORMAL`.
  4. Build label-free feature rows for the matched and window observations from a fixed, versioned feature contract derived only from eligible observation inputs and trailing-window history; no labels and no detection-month collective statistics enter training features.
  5. Fit the candidate model only on eligible trailing-window rows for that use case; predict anomaly/normal on the same matched candidate records as the baseline.
- Candidate predictions are converted to Boolean anomaly/normal using the model's fit/predict isolation outcome; model hyperparameters come only from validated `params.yaml` and are recorded in provenance.
- Using the real `scikit-learn` Isolation Forest requires the existing optional `ml` dependency group; the adapter imports it lazily so default runtime/tests do not require it.

### 1.6 Metrics and verdict contract

- For each use case, aggregate across all evaluated months over matched candidate records only:
  - actual positive = manifest-labelled anomaly; actual negative = other eligible matched record;
  - baseline prediction positive = deterministic `ANOMALY`; candidate prediction positive = model outlier.
- Confusion counts `TP`, `FP`, `FN`, `TN`; precision `TP/(TP+FP)`, recall `TP/(TP+FN)`, F1 `2PR/(P+R)`; compute exact ratios/Decimal without premature rounding; compare threshold before display rounding.
- Threshold: `candidate_precision >= baseline_precision` AND `candidate_recall >= baseline_recall` AND `candidate_f1 - baseline_f1 >= 0.05` (5 percentage points). Any undefined required metric makes the threshold result not cleared (`DOES_NOT_CLEAR_THRESHOLD`).
- Outcomes:
  - `CLEARS_THRESHOLD` — all three conditions pass;
  - `DOES_NOT_CLEAR_THRESHOLD` — evaluated but threshold not met/undefined;
  - `NOT_EVALUATED` — approved use case lacks evaluable months, matched records, valid labels, or protocol prerequisites; reason required.
- No use case approved → no result envelopes for training; closure report records deterministic-only output.

### 1.7 Report, provenance, and determinism

- The report renderer produces deterministic Markdown containing for each envelope: gate status, outcome, period range/month count, matched set count, exclusion counts, baseline/candidate confusion counts and precision/recall/F1, threshold checks, reason, provenance (dataset/manifest identity, configuration and `params.yaml` hyperparameters, seed, baseline contract/version), and the synthetic-data/no-integration limitation statement.
- Identical declared inputs/config/seed produce byte-identical report metrics and outcomes on rerun; tests use backward-compatible fake candidate models to avoid requiring `sklearn` in the default suite, plus an optional `ml`-extra adapter test when installed.
- The CLI only reads inputs and renders results; writing the committed report is an explicit human/verification step. No model artifacts are persisted; `artifacts/` and model ignore rules remain unchanged.

### 1.8 Failure behavior

| Failure | Behavior |
|---|---|
| Gate record malformed/unknown use case | Fail closed with sanitized error; no training/scoring |
| Gate record absent or approved list empty | Closure report; no training/scoring |
| Config, `params.yaml`, or manifest/dataset mismatch, unmatched label key, duplicate labels | Fail closed before loading dataset/model |
| Manifest/dataset mismatch, unmatched label key, duplicate labels | Fail closed with sanitized diagnostic; no partial report |
| Approved use case has no matched records/evaluable months | `NOT_EVALUATED` with explicit reason |
| Undefined precision/recall/F1 | Report undefined; outcome `DOES_NOT_CLEAR_THRESHOLD` |
| Optional ML dependency unavailable during real model run | Fail with actionable sanitized diagnostic; no partial result |
| Rerun differs with identical inputs | Reproducibility verification fails and reports deviation |
| Any database/network/external call attempted | Not available by design; boundary tests assert no runtime/side-effect imports or writes |

### 1.9 Test strategy

| Test file | Coverage |
|---|---|
| `tests/test_sourcing_anomaly_evaluation_config.py` | Config schema/default-free validation, canonical `params.yaml` hyperparameter validation/types, gate missing/empty/malformed/unknown/approved set, sanitized diagnostics |
| `tests/test_sourcing_anomaly_evaluation_dataset.py` | CSV+manifest loading, stable key mapping, per-use-case eligibility parity with `002`/`003` semantics, exclusion counts, duplicate/unmatched label failures, no label leakage into features |
| `tests/test_sourcing_anomaly_evaluation_metrics.py` | TP/FP/FN/TN, precision/recall/F1, undefined denominators, exact 5 pp boundary, precision/recall equality conditions, rounding-before/after comparison |
| `tests/test_sourcing_anomaly_evaluation_protocol.py` | Rolling months with full 12-month history only, trailing-window fitting without detection-month/label leakage, matched-set exclusion, outcomes, deterministic rerun, deterministic report fields, no-DB/network/clock boundary, optional sklearn adapter skip/run |
| `tests/test_sourcing_api_*.py`, existing suites | No regressions; no runtime wiring changes |

### 1.10 Verification, rollback, and handoff

- Gates: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, focused `tests/test_sourcing_anomaly_evaluation_*.py`, then full `uv run pytest`; optional real-model check with the existing `ml` extra when available.
- Actual numeric `evaluation_report.md` requires the recorded D-04 approval plus `001` dataset/manifest and `002` baseline implementation; until then the committed report is the deterministic-only closure report or explicitly marked not-yet-evaluated per recorded gate state. Verification evidence records which state applied.
- **Rollback:** delete evaluation config/package/CLI/tests, remove the report/evidence files, delete the gate record only if created for this feature; no schema, data, or runtime changes to reverse.
- **Handoff:** A separate human decision uses the report to decide whether any model is considered for future operational integration; `005-ml-reproducibility` adds tracking/tooling only if activated under D-06.

---

## 2. Resolved Plan Questions

| Question | Decision |
|---|---|
| Where does evaluation logic live? | Sourcing-owned offline package under `src/app/modules/sourcing/anomaly_evaluation/`, with thin CLI wrapper under `evaluation/ml/`; tests import package without requiring sklearn |
| How is the D-04 gate enforced? | Human-owned `d04_approval.json` in the feature folder; absent/empty → closure report; malformed/unknown → fail closed |
| How are hyperparameters governed? | `params.yaml` is canonical (D-05.1/D-06) and read read-only by `004`; evaluation config holds non-hyperparameter settings only; no MLflow or DVC usage in this feature (`005` boundary) |
| How does evaluation get data? | Generated synthetic CSVs + committed manifest read-only, no database; eligibility mapped to existing `002` observations |
| How does the real model dependency stay scoped? | `CandidateModel` protocol with lazy optional `ml` extra import for Isolation Forest; default tests use fake models |
| How is baseline produced? | Invoke existing `002` engine per month; never re-implement baseline/threshold rules |
| Where is evaluation output recorded? | Deterministic Markdown report in feature folder; CLI emits result only, no model artifact persistence |

---

## 3. Implementation Constraints

1. No changes to `001` generator/manifest, `002` engine/catalog, `003` schema/API/worker, KPI/SLA/analytics/reports/ingestion, runtime module registration, or platform jobs.
2. No new dependency; use existing optional `ml` group for scikit-learn; do not add ML packages to runtime dependencies or import scikit-learn at runtime startup/API/worker.
3. No database writes, network calls, wall-clock reads, job submission, signal emission, or external tracking tools.
4. No label leakage into model fitting/features; no detection-month data in fitting; no fabricated missing values.
5. No silent defaults in gate/config/dataset validation; diagnostics contain no secrets/raw config dumps.
6. Threshold is the approved D-05 rule; do not tune it on evaluation labels; undefined metrics fail closed.
7. Report includes synthetic-data limitation and no operational integration statement; `CLEARS_THRESHOLD` does not authorize integration.

---

## 4. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Gate approval is absent while implementation proceeds | Implementation/tests use fixtures; report remains closure/not-evaluated until D-04 approval plus 001/002 exist |
| Eligibility mapping drifts from 002/003 | Reuse existing input/fact helpers and test parity against shared fixtures; no duplicate metric formulas |
| Label or detection-month leakage inflates model performance | Fitting strictly on trailing window; labels scoring-only; protocol tests assert model sees no labels/detection-month rows |
| Default environment lacks scikit-learn | Lazy adapter import + fake model protocol; optional `ml` extra test/real run |
| Metrics rounding changes 5 pp verdict | Compute exact ratios before comparison; test exact boundary cases |
| Synthetic record classification confused with production evidence | Report limitation/caveat and no-integration statement; no operational writes |
| Extra evaluator code creates runtime coupling | No imports from API/worker/module startup; scope check verifies runtime diff unchanged |

---

## 5. Approval

**Feature spec:** Approved — 2026-12-15 by the project owner.  
**Feature plan:** Approved — 2026-12-15 by the project owner.  
**Feature tasks:** Approved — see [`tasks.md`](tasks.md); approved 2026-12-15.  
**Plan amendment (2026-12-15, approved 2026-12-15):** Hyperparameter source aligned to D-05.1/D-06 and the `005` clarification — canonical `params.yaml` is consumed read-only by `004`, and evaluation configuration holds non-hyperparameter settings only. Alignment recorded before implementation authorization.  
**Implementation authorization:** Not granted — awaiting explicit execution authorization.
