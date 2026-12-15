# 004 — ML Candidate Evaluation Against Deterministic Baselines: Tasks

**Status:** Approved — feature tasks approved by the project owner 2026-12-15; implementation not yet authorized  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-15) · [`plan.md`](plan.md)  
**Phase stage:** Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D04, M4-D05/D-05.1, M4-D06 boundary

---

## Prerequisites and Ordering

- Spec approved 2026-12-15; plan approved and explicit implementation authorization issued before implementation starts.
- Prerequisite for a real numeric evaluation report: human D-04 approval record (`d04_approval.json`), `001` synthetic dataset + manifest implementation, and `002` deterministic baseline implementation. Code/tests may be implemented against fixtures/closure state first.
- Dependency spine: `1.1 → 1.2 → 1.3 → 1.4`; `1.1 → 2.1 → 2.2`; `1.1 → 2.3 → 2.4`; `1.1, 1.3 → 3.1 → 3.2 → 3.3`; `2.4, 3.3 → 3.4`; `3.4 → 4.1 → 4.2 → 4.3 → 4.4 → 4.5`.
- Tasks must not modify runtime API/worker wiring, database schema, existing datasets/baseline/persistence, or add runtime ML dependencies.

---

## Phase 1 — Gate, Configuration, and Domain Types

### Task 1.1 — Define evaluation domain types
- **Objective:** Establish immutable result, metric, outcome, and provenance records matching spec §4.
- **Covers:** FR-ML-10–16; AC-05, AC-07.
- **Scope:** `Outcome` (`CLEARS_THRESHOLD`, `DOES_NOT_CLEAR_THRESHOLD`, `NOT_EVALUATED`), `ConfusionCounts`, `MetricSet`, `ThresholdCheck`, `EvaluationResult` with approved-use-case/provenance fields; no I/O logic.
- **Files:** `src/app/modules/sourcing/anomaly_evaluation/types.py`, `src/app/modules/sourcing/anomaly_evaluation/__init__.py`.
- **Depends on:** none.
- **Done when:** Frozen typed records cover every §4 field and are importable.
- **Validation:** Type check; used by later tasks.

### Task 1.2 — Add evaluation configuration and atomic loader
- **Objective:** Provide validated offline evaluation configuration plus canonical `params.yaml` hyperparameter loading without MLflow or DVC.
- **Covers:** FR-ML-04, FR-ML-16, FR-ML-18; AC-03, AC-08, AC-09.
- **Scope:** Add `config/anomaly_evaluation.yaml` with version, evaluation/feature-contract versions, and seed; read Isolation Forest hyperparameters read-only from canonical `params.yaml` (D-05.1/D-06, `005` contract); implement strict all-or-nothing parsing (reject missing/unknown/duplicate keys, invalid types/ranges), immutable result, sanitized error.
- **Files:** `config/anomaly_evaluation.yaml`, `src/app/modules/sourcing/anomaly_evaluation/config.py`.
- **Depends on:** 1.1.
- **Done when:** Valid config loads; malformed/unknown values fail closed with no defaults or raw dumps.
- **Validation:** Tests in Task 1.4.

### Task 1.3 — Implement D-04 gate record contract and loader
- **Objective:** Enforce recorded human approval per use case and support deterministic-only closure.
- **Covers:** FR-ML-01, FR-ML-02; AC-01.
- **Scope:** Define human-owned `d04_approval.json` schema (`approval_reference`, `approval_date`, `approved_use_cases` subset of three use cases); absent/empty approved list yields empty approved set; malformed/unknown/duplicate use cases fail closed; never infer approval from assessment text.
- **Files:** `reports/docs/phases/m4/004-ml-evaluation/d04_approval.json` (contract only; created when human decision exists), `src/app/modules/sourcing/anomaly_evaluation/config.py`.
- **Depends on:** 1.2.
- **Done when:** Gate states (absent/empty/approved/subset/malformed) produce the specified approved set or sanitized error.
- **Validation:** Tests in Task 1.4.

### Task 1.4 — Test configuration and D-04 gate loader
- **Objective:** Lock validation, approval enforcement, and sanitized diagnostics.
- **Covers:** FR-ML-01, FR-ML-02, FR-ML-16, FR-ML-18; AC-01, AC-08.
- **Scope:** Test valid config and canonical `params.yaml` hyperparameters, each invalid type/unknown/missing field, absent/empty gate, approved subsets, malformed gate/unknown use case/duplicate entries, no raw config values/paths in errors.
- **Files:** `tests/test_sourcing_anomaly_evaluation_config.py`.
- **Depends on:** 1.3.
- **Done when:** All config/gate tests pass offline.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_evaluation_config.py`.

---

## Phase 2 — Dataset, Baseline, and Candidate Adapters

### Task 2.1 — Implement dataset and label adapter
- **Objective:** Load generated synthetic CSVs and committed manifest read-only into typed eligible observations, manifest keys, and exclusion counts.
- **Covers:** FR-ML-02, FR-ML-03, FR-ML-07, FR-ML-08, FR-ML-09; AC-02, AC-04.
- **Scope:** Read CSVs/manifest without DB/network; map rows to `002` observation types using M3 eligibility semantics for all three use cases; key eligible records by manifest stable key; index manifest anomalies by `(use_case, entity, key)`; treat unlisted eligible records as negatives; track exclusion counts; fail on unmatched/duplicate labels or dataset/manifest mismatch; never fabricate values.
- **Files:** `src/app/modules/sourcing/anomaly_evaluation/dataset.py`.
- **Depends on:** 1.1, `001`/`002` contracts.
- **Done when:** Adapter returns label-free observations/features + label map + exclusion counts for a dataset fixture; failures are sanitized.
- **Validation:** Tests in Task 2.2.

### Task 2.2 — Test dataset eligibility, keys, and exclusions
- **Objective:** Verify parity with M3 eligibility and correct label alignment/exclusion accounting.
- **Covers:** FR-ML-02, FR-ML-03, FR-ML-07–09; AC-02, AC-04.
- **Scope:** Fixture datasets covering eligible/anomalous/normal records, cancelled/unlinked/ambiguous/missing-input/zero-quote/currency-mismatch/quarantined exclusions per use case; unmatched/duplicate label failure; no label leakage; no DB/network use.
- **Files:** `tests/test_sourcing_anomaly_evaluation_dataset.py`.
- **Depends on:** 2.1.
- **Done when:** All dataset tests pass with focused fixtures (and synthetic dataset fixture when available).
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_evaluation_dataset.py`.

### Task 2.3 — Implement deterministic baseline adapter
- **Objective:** Obtain deterministic classifications from `002` for each detection month without duplicating rules.
- **Covers:** FR-ML-03, FR-ML-05, FR-ML-08; AC-02, AC-03.
- **Scope:** For each detection month/window, load validated threshold catalog, call `002` engine with extracted observations for all approved use cases, map results by stable entity key; propagate `INSUFFICIENT_DATA`; no modification to `002`.
- **Files:** `src/app/modules/sourcing/anomaly_evaluation/baseline.py`.
- **Depends on:** 1.1, `002` implementation contract.
- **Done when:** Baseline adapter returns exact `002` classifications/evidence with no re-implementation.
- **Validation:** Covered by protocol tests in Task 3.4 and fixture checks.

### Task 2.4 — Implement candidate model adapter
- **Objective:** Provide label-free Isolation Forest fit/predict behind an injectable protocol with scoped optional dependency.
- **Covers:** FR-ML-04, FR-ML-06, FR-ML-17; AC-03, AC-08, AC-09.
- **Scope:** Define `CandidateModel` protocol and Isolation Forest adapter: lazy import of scikit-learn from existing `ml` extra; fit with validated hyperparameters from canonical `params.yaml` on trailing-window feature rows only; deterministic seed; predict Boolean anomaly on candidate feature rows; no labels, no detection-month fitting, no artifact writes, no runtime import.
- **Files:** `src/app/modules/sourcing/anomaly_evaluation/model.py`.
- **Depends on:** 1.1.
- **Done when:** Fake model works without sklearn; real adapter fails sanitized when optional dep absent; adapter uses only supplied feature rows/config.
- **Validation:** Adapter tests in Task 3.4 (optional `ml`-extra test skipped when unavailable).

---

## Phase 3 — Metrics, Evaluator, Report, and Entrypoint

### Task 3.1 — Implement metrics and threshold logic
- **Objective:** Compute confusion counts, precision/recall/F1, undefined handling, and approved D-05 verdict exactly.
- **Covers:** FR-ML-10–13; AC-05, AC-06.
- **Scope:** Matched-set metric functions using exact ratios/Decimal before display rounding; undefined denominator handling; threshold only when precision ≥ baseline precision, recall ≥ baseline recall, and F1 uplift ≥ 0.05; any undefined metric does not clear.
- **Files:** `src/app/modules/sourcing/anomaly_evaluation/metrics.py`.
- **Depends on:** 1.1.
- **Done when:** Metric/threshold functions are pure and cover boundary cases without floats before comparison.
- **Validation:** Tests in Task 3.4.

### Task 3.2 — Implement rolling evaluator and report renderer
- **Objective:** Orchestrate gate enforcement, rolling monthly evaluation, outcomes, provenance, and deterministic report content.
- **Covers:** FR-ML-01–16; AC-01–AC-08.
- **Scope:** Derive detection months with full trailing 12-month history and eligible candidates; enforce gate/no-approval closure; per approved use case loop baseline/model/metrics; build matched set and exclusion counts; set `NOT_EVALUATED` for no evaluable data; record provenance; render deterministic Markdown with all §4 fields and limitation statement.
- **Files:** `src/app/modules/sourcing/anomaly_evaluation/evaluator.py`, `src/app/modules/sourcing/anomaly_evaluation/report.py`.
- **Depends on:** 1.3, 2.1, 2.3, 2.4, 3.1.
- **Done when:** Evaluator produces complete result envelopes and deterministic report text; no model/scoring on gate closure.
- **Validation:** Tests in Task 3.4.

### Task 3.3 — Add offline CLI entrypoint
- **Objective:** Expose an offline command to run evaluation or closure report from committed inputs.
- **Covers:** FR-ML-14–18; AC-07–AC-10.
- **Scope:** Thin wrapper under `evaluation/ml/` accepting manifest/dataset/config/gate paths and optional report output; emits canonical result/report without DB/network/job/API calls; sanitized non-zero failures; no model artifact persistence.
- **Files:** `evaluation/ml/evaluate_anomalies.py`.
- **Depends on:** 3.2.
- **Done when:** CLI can render closure report without sklearn and run a fixture evaluation with an injected/fake model; real model run requires optional `ml` extra.
- **Validation:** CLI/report tests in Task 3.4.

### Task 3.4 — Test metrics, rolling protocol, reproducibility, and boundaries
- **Objective:** Prove gate/protocol correctness, leakage prevention, threshold behavior, determinism, and no-side-effect boundaries.
- **Covers:** FR-ML-01–18; AC-01–AC-10.
- **Scope:** Use fake candidate model to test rolling months (only full 12-month history), fitting rows exclude detection month and labels, matched-set exclusions/counts, outcome transitions including undefined metrics and 5 pp/precision/recall boundaries, deterministic identical reruns, report fields/caveat, gate closure/no training, config/params/dataset failure; static check evaluation modules/runtime don't import APIs/DB/network/clock or expose secrets; optional `ml`-extra Isolation Forest adapter test skipped when unavailable.
- **Files:** `tests/test_sourcing_anomaly_evaluation_metrics.py`, `tests/test_sourcing_anomaly_evaluation_protocol.py`.
- **Depends on:** 2.4, 3.3.
- **Done when:** All offline tests pass without scikit-learn; optional adapter test passes when `ml` extra installed or is explicitly skipped.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_evaluation_metrics.py tests/test_sourcing_anomaly_evaluation_protocol.py`.

---

## Phase 4 — Report, Verification, and Scope Check

### Task 4.1 — Produce committed evaluation report for current gate state
- **Objective:** Commit the report required by FR-ML-14/15 using the implemented renderer.
- **Covers:** FR-ML-14, FR-ML-15; AC-07.
- **Scope:** If recorded D-04 approvals exist and `001` dataset/manifest + `002` baseline are available, run the evaluation and commit the numeric per-use-case report; if no approval exists, commit the deterministic-only closure report; if approval exists but prerequisites are not yet implemented, record the exact blocked/pending reason rather than fabricating metrics.
- **Files:** `reports/docs/phases/m4/004-ml-evaluation/evaluation_report.md`.
- **Depends on:** 3.4.
- **Done when:** Report matches current gate state, contains all required §4 fields/sections, and states limitations/no-integration.
- **Validation:** Review rendered content against spec §4/§5.

### Task 4.2 — Run static quality gates
- **Objective:** Verify format, lint, and strict typing, including optional dependency typing boundaries.
- **Covers:** AC-11.
- **Scope:** `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`; no unapproved suppressions; no runtime dependency additions.
- **Depends on:** 4.1.
- **Done when:** All static gates pass.
- **Validation:** Recorded command output.

### Task 4.3 — Run focused and full test suites
- **Objective:** Confirm evaluation features and prior suites pass.
- **Covers:** AC-11.
- **Scope:** Run evaluation test files, optional `ml`-extra adapter check if available, then full `uv run pytest`; disclose skips and whether real model dependency was installed.
- **Depends on:** 4.2.
- **Done when:** All tests pass or skips/limitations are explicitly documented.
- **Validation:** Recorded results.

### Task 4.4 — Verify scope, boundaries, and no-runtime regression
- **Objective:** Prove the diff matches the plan and adds no operational coupling or out-of-scope changes.
- **Covers:** AC-09, AC-11; spec constraints.
- **Scope:** Review `git status`/`git diff --stat`: only evaluation config/package/CLI/tests/report/evidence/gate contract changed; no runtime API/worker/module registration, schema, dataset/manifest, 002/003, KPI/SLA/analytics/report/ingestion, MLflow/DVC/params.yaml, or unrelated files; static import check confirms no runtime import of evaluation package and no side-effect dependencies.
- **Depends on:** 4.3.
- **Done when:** Diff matches plan §1.1 and no secrets/unrelated changes.
- **Validation:** `git status` and `git diff --stat` review.

### Task 4.5 — Write verification evidence record
- **Objective:** Capture reproducible evidence, skips, gate state, and residual risks.
- **Covers:** AC-11; DoD items 3–5.
- **Scope:** Commands/results, optional-dependency skips, gate state at verification time, AC-to-test mapping, synthetic-data limitations, no-operational-integration note, rollback note.
- **Files:** `reports/docs/phases/m4/verification/004_ml_evaluation_verification.md`.
- **Depends on:** 4.4.
- **Done when:** Record is complete, accurate, and links approved spec/plan.
- **Validation:** Review against spec §8 and plan §1.10.

---

## Acceptance Traceability

| Spec criterion | Tasks |
|---|---|
| AC-01 gate enforcement / no approval closure | 1.3, 1.4, 3.2, 3.4 |
| AC-02 consume synthetic dataset/manifest and baseline without modifying | 2.1, 2.2, 2.3, 3.4 |
| AC-03 Isolation Forest per use case, rolling window fitting, no leakage | 1.2, 2.3, 2.4, 3.2, 3.4 |
| AC-04 matched set, exclusions counted separately | 2.1, 2.2, 3.2, 3.4 |
| AC-05 precision/recall/F1 and confusion counts | 1.1, 3.1, 3.4 |
| AC-06 threshold exactness/undefined fail closed | 3.1, 3.4 |
| AC-07 report complete per use case or closure | 3.2, 3.3, 3.4, 4.1 |
| AC-08 provenance and deterministic reruns | 1.2, 3.2, 3.4 |
| AC-09 no operational side effects/secrets/runtime coupling | 2.4, 3.3, 3.4, 4.4 |
| AC-10 fail-closed diagnostics/no partial artifact | 1.4, 2.2, 3.2, 3.4 |
| AC-11 no regressions and quality gates | 4.2, 4.3, 4.4, 4.5 |

## Plan Approval

**Feature tasks:** Approved — 2026-12-15 by the project owner.  
**Tasks amendment (2026-12-15, approved 2026-12-15):** Aligned Task 1.2/1.4/2.4/3.4 with canonical `params.yaml` hyperparameter loading per D-05.1/D-06 and the `005` clarification.  
**Implementation authorization:** Not granted.
