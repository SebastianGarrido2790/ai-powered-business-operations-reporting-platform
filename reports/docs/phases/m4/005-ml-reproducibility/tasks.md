# 005 — ML Experiment Tracking and Reproducibility Tooling: Tasks

**Status:** Approved — feature tasks approved by the project owner 2026-12-15; implementation not yet authorized  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-15) · [`plan.md`](plan.md)  
**Phase stage:** Conditional Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D06 (approved — Batch 3), M4-D05/D-05.1, M4-D04 gate; SDD `004` boundary

---

## Prerequisites and Ordering

- Spec approved 2026-12-15; plan approved and explicit implementation authorization issued before implementation starts.
- Real tracked run prerequisite: `004` evaluation implementation/report and at least one D-04-approved use case; `001`/`002` implementations for actual numeric runs. Until then, tests use fakes and the committed record reports closure/pending activation.
- Dependency spine: `1.1 → 1.3`; `1.2 → 1.3`; `1.1 → 2.1 → 2.2`; `2.1, 2.2, 1.2 → 3.1`; `3.1 → 3.2`; `3.2 → 4.1 → 4.2 → 4.3 → 4.4 → 4.5`.
- Tasks must not modify runtime/API/worker/schema, DVC files/remotes, `004` evaluator/metrics/report logic, or operational data.

---

## Phase 1 — Canonical Parameters and Dependency Scope

### Task 1.1 — Populate canonical `params.yaml` hyperparameter contract
- **Objective:** Make `params.yaml` the populated single source of approved Isolation Forest tunables read read-only by `004`.
- **Covers:** FR-RP-04, FR-RP-05; AC-02.
- **Scope:** Populate `isolation_forest.n_estimators: 100` (positive integer) and `isolation_forest.contamination: "auto"` (`"auto"` or numeric in `(0, 0.5]`); keep seeds/versions/non-hyperparameter settings in `004` config; define no duplicate hyperparameter block and no silent defaults.
- **Files:** `params.yaml`.
- **Depends on:** none.
- **Done when:** `params.yaml` contains valid canonical values only; loader contract in `004` can validate missing/unknown/duplicate/invalid entries.
- **Validation:** Tests in Task 1.3 and `004` config contract.

### Task 1.2 — Add MLflow as ML-extra-only dependency
- **Objective:** Introduce MLflow only in the optional ML engineering dependency group without touching runtime dependencies.
- **Covers:** FR-RP-15; AC-10.
- **Scope:** Add `mlflow` to `[project.optional-dependencies].ml` in `pyproject.toml`; update lockfile consistently; keep runtime `dependencies` unchanged; do not add DVC or tracking server packages.
- **Files:** `pyproject.toml`, `uv.lock`.
- **Depends on:** none.
- **Done when:** dependency metadata resolves with `ml` extra and runtime dependency list is unchanged.
- **Validation:** Dependency-scope test in Task 1.3; `uv lock --check` when available.

### Task 1.3 — Test parameter contract and dependency scope
- **Objective:** Lock canonical params validation and optional-dependency isolation.
- **Covers:** FR-RP-04, FR-RP-05, FR-RP-15; AC-02, AC-09, AC-10.
- **Scope:** Test populated values/types; missing/unknown/duplicate/invalid rejection through `004` config loader; read-only/no duplicate hyperparameter source; assert `mlflow` only in optional `ml` extra, no runtime dependency addition, no DVC dependency/import; no runtime import of tracking package.
- **Files:** `tests/test_sourcing_anomaly_reproducibility_params.py`.
- **Depends on:** 1.1, 1.2, `004` config loader contract.
- **Done when:** All focused tests pass offline; runtime dependency assertions pass.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_reproducibility_params.py`.

---

## Phase 2 — Activation, Local Store Guard, and MLflow Adapter

### Task 2.1 — Implement activation predicate, local store guard, and tracker protocol
- **Objective:** Define when tracked mode runs and what a tracker must accept/return, without importing MLflow.
- **Covers:** FR-RP-01, FR-RP-02, FR-RP-03, FR-RP-06, FR-RP-12, FR-RP-13, FR-RP-17; AC-01, AC-03, AC-07.
- **Scope:** Pure activation check requiring at least one D-04-approved use-case result envelope; skip/closure result when absent; local filesystem path validation rejecting URI schemes/remote endpoints; immutable tracking request/result types with run identifier; `RunTracker` protocol; sanitized `TrackingError`; no MLflow import.
- **Files:** `src/app/modules/sourcing/anomaly_reproducibility/__init__.py`, `src/app/modules/sourcing/anomaly_reproducibility/tracking.py`.
- **Depends on:** 1.1.
- **Done when:** Guard functions are importable without MLflow and return deterministic activation/closure or sanitized local-path errors.
- **Validation:** Covered in Task 3.2.

### Task 2.2 — Implement lazy MLflow local file-store adapter
- **Objective:** Log one complete local MLflow run per tracked evaluation with report artifact and fail-closed cleanup.
- **Covers:** FR-RP-06, FR-RP-07, FR-RP-08, FR-RP-09, FR-RP-10, FR-RP-11, FR-RP-12, FR-RP-13, FR-RP-17; AC-04, AC-05, AC-06, AC-07.
- **Scope:** Lazy import `mlflow`; configure local file-store path only (default used by CLI `mlruns/`); fixed experiment; log params/tags/metrics for effective hyperparameters, config/versions/seed, gate/use cases, dataset/manifest identity, baseline version, per-use-case outcomes/threshold/counts/precision/recall/F1 (undefined explicit, not fabricated), and report artifact; return run ID; on partial/complete failure attempt cleanup/mark failed, raise sanitized error; never log model binaries or registry entries.
- **Files:** `src/app/modules/sourcing/anomaly_reproducibility/tracking.py`.
- **Depends on:** 2.1.
- **Done when:** Adapter works with fake/injected local store tests and optional real MLflow when installed; failure yields sanitized error/no successful run ID.
- **Validation:** Tests in Task 3.2; optional real MLflow test skipped/disclosed if unavailable.

---

## Phase 3 — Opt-In Evaluation Entrypoint Integration and Tests

### Task 3.1 — Add opt-in `--track` mode to evaluation entrypoint
- **Objective:** Expose tracked evaluation without changing default `004` evaluation or report behavior.
- **Covers:** FR-RP-01, FR-RP-02, FR-RP-03, FR-RP-09, FR-RP-11, FR-RP-12, FR-RP-15, FR-RP-17; AC-01, AC-03, AC-06, AC-07, AC-08.
- **Scope:** Add explicit `--track` flag to CLI; default path imports no MLflow and performs no store writes; after successful evaluation/report, if activated call adapter with computed result/report and local `mlruns/`; if no approved use case, emit closure note/no run; on tracking failure exit nonzero sanitized with no run ID; print run identifier on success; no evaluator/metrics/report-content changes; no remote-store option.
- **Files:** `evaluation/ml/evaluate_anomalies.py`.
- **Depends on:** 2.1, 2.2, 1.2.
- **Done when:** CLI supports untracked default and opt-in tracked mode with required outputs/failure semantics.
- **Validation:** Tests in Task 3.2.

### Task 3.2 — Test activation, tracking content, failure behavior, and boundaries
- **Objective:** Prove tracking contract, parity, local-only isolation, and no-side-effect boundaries.
- **Covers:** FR-RP-01–FR-RP-17; AC-01–AC-10.
- **Scope:** Fake tracker tests for activation/no-approval closure/no MLflow access, untracked mode no import/store, local path acceptance/remote URI rejection; logging of params/tags/metrics/provenance/report artifact/run ID and undefined metric representation; failure cleanup/sanitized diagnostic/no partial success; tracked-vs-untracked identical metrics/verdicts/substantive report content; static/dynamic checks for no runtime/DB/network/DVC/model-registry/secret exposure; optional real MLflow adapter test skipped if unavailable.
- **Files:** `tests/test_sourcing_anomaly_reproducibility_tracking.py`.
- **Depends on:** 3.1.
- **Done when:** All focused tests pass offline; optional real MLflow test passes or is explicitly skipped/disclosed.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_reproducibility_params.py tests/test_sourcing_anomaly_reproducibility_tracking.py`.

---

## Phase 4 — Tracking Record, Verification, and Scope Check

### Task 4.1 — Produce committed tracking record for current activation state
- **Objective:** Commit the record required by spec §4/§7 documenting activation status and tracked-run reference.
- **Covers:** FR-RP-01, FR-RP-02, FR-RP-09, FR-RP-14; AC-01, AC-06, AC-09.
- **Scope:** If activated `004` execution and tracked run exist, record activation reference, MLflow run ID, local store reference, parameters/provenance summary, per-use-case results reference, report artifact reference, and limitations; if no D-04 approved use case or prerequisites not implemented, record closure/pending-activation reason with no fabricated run ID and note deterministic baselines remain operational output; note DVC deferred.
- **Files:** `reports/docs/phases/m4/005-ml-reproducibility/tracking_record.md`.
- **Depends on:** 3.2.
- **Done when:** Record accurately matches current gate/activation state and contains required content or closure reason.
- **Validation:** Review against spec §4/§5 and plan §1.5/§1.7.

### Task 4.2 — Run static quality gates
- **Objective:** Verify formatting, lint, and strict typing for new/modified code.
- **Covers:** AC-11.
- **Scope:** `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`; no suppressions or runtime dependency additions.
- **Depends on:** 4.1.
- **Done when:** All static gates pass.
- **Validation:** Recorded command output.

### Task 4.3 — Run focused and full test suites
- **Objective:** Confirm new tests and all prior suites pass.
- **Covers:** AC-11.
- **Scope:** Run focused reproducibility tests, optional real MLflow adapter check when `ml` extra available, then full `uv run pytest`; disclose skips and whether MLflow was installed.
- **Depends on:** 4.2.
- **Done when:** All tests pass or skips/limitations are explicitly documented.
- **Validation:** Recorded results.

### Task 4.4 — Verify scope, boundaries, and no-runtime/DVC regression
- **Objective:** Prove the diff matches the plan and introduces no operational coupling or out-of-scope changes.
- **Covers:** AC-09, AC-10, AC-11; spec constraints.
- **Scope:** Review `git status`/`git diff --stat`: only `params.yaml`, optional ML dependency/lockfile, reproducibility package, minimal CLI flag, tests, tracking record, evidence, and approved `004` plan/tasks amendment included; no runtime API/worker/module registration, schema, dataset/manifest, baseline/catalog, persistence/API/view, KPI/SLA/analytics/report/ingestion, DVC/`.dvc`, or unrelated changes; static check confirms no runtime import of tracking package and no remote store/secrets/model artifacts.
- **Depends on:** 4.3.
- **Done when:** Diff matches plan §1.1 and no secrets/unintended changes exist.
- **Validation:** `git status` and `git diff --stat` review.

### Task 4.5 — Write verification evidence record
- **Objective:** Capture reproducible evidence, skips, activation state, limitations, and residual risks.
- **Covers:** AC-11; DoD items 3–5.
- **Scope:** Commands/results, optional MLflow dependency test outcome, activation/gate state at verification, AC-to-test mapping, local-only/synthetic-data limitations, DVC-deferred note, rollback note, and no-operational-integration note.
- **Files:** `reports/docs/phases/m4/verification/005_ml_reproducibility_verification.md`.
- **Depends on:** 4.4.
- **Done when:** Record is complete, accurate, and links approved spec/plan and tracking record.
- **Validation:** Review against spec §8 and plan §1.7.

---

## Acceptance Traceability

| Spec criterion | Tasks |
|---|---|
| AC-01 activation only with >=1 D-04-approved use case; closure otherwise | 2.1, 3.1, 3.2, 4.1 |
| AC-02 canonical `params.yaml`; invalid/missing fail closed | 1.1, 1.3, 2.1, 3.2 |
| AC-03 opt-in tracking; untracked MLflow-free and unchanged | 2.1, 3.1, 3.2 |
| AC-04 one local file-backed run with full params/provenance | 2.2, 3.1, 3.2, 4.1 |
| AC-05 per-use-case §4 fields logged | 2.2, 3.2 |
| AC-06 report artifact, run ID exposed, no model binaries/registry | 2.2, 3.1, 3.2, 4.1 |
| AC-07 failure/incomplete tracking fail closed sanitized | 2.1, 2.2, 3.1, 3.2 |
| AC-08 tracked vs untracked parity | 3.1, 3.2 |
| AC-09 DVC untouched/deferred | 1.3, 3.2, 4.1, 4.4 |
| AC-10 ML-extra-only dependency; no runtime/operational side effects/secrets | 1.2, 1.3, 2.2, 3.1, 3.2, 4.4 |
| AC-11 no regressions and quality gates | 4.2, 4.3, 4.4, 4.5 |

## Plan Approval

**Feature tasks:** Approved — 2026-12-15 by the project owner.  
**Implementation authorization:** Not granted.
