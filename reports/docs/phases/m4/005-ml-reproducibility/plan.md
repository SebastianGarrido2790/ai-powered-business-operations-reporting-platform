# 005 — ML Experiment Tracking and Reproducibility Tooling: Plan

**Status:** Approved — feature plan approved by the project owner 2026-12-15; implementation not yet authorized  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-15) · [`tasks.md`](tasks.md)  
**Phase stage:** Conditional Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D06 (approved — Batch 3, Option B: MLflow only, DVC deferred); M4-D05/D-05.1 (approved — Batch 3); M4-D04 (activation gate); SDD `004` boundary  
**Governing requirements:** PRD §8.1, §8.4; ADR-012, ADR-014; INV-003, INV-006, INV-010, INV-011, INV-014, INV-017

---

## 1. Implementation Approach

### 1.1 Change map

| Area | Artifact | Change |
|---|---|---|
| Canonical hyperparameters | `params.yaml` (existing) | Populate the approved Isolation Forest hyperparameter values consumed read-only by `004`: `isolation_forest.n_estimators` and `isolation_forest.contamination`; no duplicate hyperparameter source |
| Dependency scope | `pyproject.toml`, `uv.lock` (existing) | Add `mlflow` only to the existing optional `ml` extra; no runtime dependency addition |
| Reproducibility package | `src/app/modules/sourcing/anomaly_reproducibility/__init__.py` (new) | Public tracking exports only |
| Activation, store guard, adapter | `src/app/modules/sourcing/anomaly_reproducibility/tracking.py` (new) | Activation predicate from `004` result envelopes; local-store path validation; `RunTracker` protocol; lazy-import MLflow local file-store adapter; complete-run content mapping; fail-closed cleanup |
| Evaluation entrypoint | `evaluation/ml/evaluate_anomalies.py` (existing from `004`) | Minimal opt-in `--track` flag; default evaluation flow and report content unchanged; invoke tracker only after successful evaluation and only when an approved use case was evaluated; print run identifier; sanitized nonzero failure |
| Tests | `tests/test_sourcing_anomaly_reproducibility_params.py`, `tests/test_sourcing_anomaly_reproducibility_tracking.py` (new) | Params contract/dependency scope; activation/closure, local store guard, fake/adapter logging, failure cleanup, untracked parity, no-DVC/no-runtime boundaries; optional real MLflow test |
| Tracking record | `reports/docs/phases/m4/005-ml-reproducibility/tracking_record.md` (new) | Committed activation state and tracked-run identifier/reference for the current gate state, or closure/pending state |
| Verification evidence | `reports/docs/phases/m4/verification/005_ml_reproducibility_verification.md` (new) | Commands, results, skips, activation state, limitations, residual risks |

**No changes to** `dvc.yaml`, `.dvc`, DVC remotes, `004` evaluator/metrics/threshold/model/report logic, runtime API/worker/module registration, schema/migrations/tables, `001` dataset/manifest, `002` baseline/catalog, `003` persistence/API/view, KPI/SLA/analytics/report/ingestion behavior, or `.gitignore` (existing `mlruns/` and `mlflow.db` ignore rules are reused).

### 1.2 Component responsibilities

| Component | Responsibility | Must not do |
|---|---|---|
| `params.yaml` | Hold canonical Isolation Forest tunable values consumed read-only by `004` | Duplicate hyperparameters in evaluation config; store seeds/versions; silently add defaults |
| Activation/store guard | Determine whether a tracked run is required from approved use-case result envelopes and validate a local filesystem store path | Infer activation from unrelated flags; accept remote URI schemes or network endpoints |
| MLflow adapter | Lazy-import MLflow; create one local file-backed run; log params, tags, defined metrics, provenance, and report artifact; return run ID | Import MLflow at runtime startup; use servers/remote stores; log model binaries or register models; alter evaluation results |
| Entrypoint hook | Add explicit `--track` opt-in; call tracker after evaluation/report succeeds; emit run ID; handle failure | Change evaluation calculations/report content; track when no approved use case ran; print a run ID after failed/incomplete tracking |
| Tests/evidence | Prove contract and boundaries with fake tracker by default; optional real MLflow adapter test | Require MLflow in default offline suite or runtime; write operational/DB data |

### 1.3 Canonical `params.yaml` contract

- `params.yaml` is populated with the two approved Isolation Forest tunables under an `isolation_forest` mapping:
  - `n_estimators: 100` (positive integer);
  - `contamination: "auto"` (either `"auto"` or a numeric value in `(0, 0.5]` accepted by the candidate model).
- These are the approved tunable settings only; `seed`, `version`, `evaluation_version`, `feature_contract_version`, and non-hyperparameter settings remain in `config/anomaly_evaluation.yaml` under the amended `004` plan.
- Existing `004` configuration loading validates `params.yaml` atomically before fitting: missing/unknown/duplicate keys, wrong types, booleans for numbers/strings, and out-of-range values fail closed with sanitized diagnostics; no silent defaults.
- `005` owns the `params.yaml` file/contract and its tests; `004` consumes it read-only and never writes it. Hyperparameter changes are explicit versioned edits, never derived from evaluation labels.

### 1.4 Activation, tracking, and store contract

- Activation predicate: tracking applies only when `004` evaluation produced at least one result envelope for a D-04-approved use case.
- If `004` produced no approved use-case envelopes (absence/empty approved set or deterministic-only closure), `--track` performs no MLflow import/store access/run and emits a closure note with no run identifier; the committed tracking record documents closure.
- If `--track` is absent, the entrypoint does not import the reproducibility adapter/MLflow and performs no tracking store writes.
- When `--track` is present and activation holds, call the tracker after evaluation and report rendering complete; failure of tracking makes the command fail closed with a sanitized nonzero diagnostic and no successful run identifier.
- Store contract:
  - default local file-backed root is the Git-ignored repository path `mlruns/` (artifact store within it);
  - adapter accepts only a local filesystem path; rejects URI schemes/remote endpoints (for example `http`, `https`, `s3`, `gs`, `sqlite`, `postgresql`, `file://` remote forms) and never configures a tracking server or external store;
  - tests may inject temporary local directories through the adapter, but committed/default storage remains ignored and contains no secrets or real data.

### 1.5 Tracked-run content and failure behavior

- One MLflow run per tracked evaluation run in a fixed experiment (for example `sourcing-anomaly-evaluation`).
- Logged parameters/tags:
  - effective model hyperparameters from `params.yaml`;
  - evaluation configuration versions and seed, baseline contract/version, dataset/manifest identity, gate reference, approved use-case set, evaluation version/material provenance;
  - per-use-case outcome, threshold check status, reason, matched/exclusion/period counts, and labels identifying each use case's metrics.
- Logged metrics: per-use-case confusion counts and precision, recall, F1 only when defined; undefined metrics are recorded with explicit undefined status tags/fields and are never fabricated as zero or passing values.
- Logged artifact: generated evaluation report only. No model artifacts, registry entries, or production identifiers.
- Run identifier is returned by the adapter and exposed in the entrypoint's tracked output/evidence; the committed tracking record references it.
- Failure handling:
  - invalid store path/URI, MLflow unavailable, run creation failure, parameter/metric/artifact logging failure, or incomplete run finalization → attempt to delete or mark the incomplete run, raise a sanitized error, exit nonzero, and do not report a completed run identifier;
  - existing untracked evaluation behavior and outcomes remain unchanged.
- No changes to `004` metrics/verdicts or substantive report content; tracking operates on the already computed result/report.

### 1.6 Test strategy

| Test file | Coverage |
|---|---|
| `tests/test_sourcing_anomaly_reproducibility_params.py` | Populated `params.yaml` structure/values/types, unknown/missing/duplicate/invalid rejection through the `004` config contract, read-only consumption, no duplicate hyperparameter source, dependency group scope (MLflow only in optional `ml` extra; no runtime deps/imports) |
| `tests/test_sourcing_anomaly_reproducibility_tracking.py` | Activation/no-approval closure/no run, untracked mode no MLflow/store, local path acceptance and remote URI rejection, fake tracker logging of params/metrics/tags/provenance/report artifact/run ID, undefined metric representation, failure cleanup and sanitized diagnostic, tracked-vs-untracked parity, no DVC/runtime/DB/network/secret side effects; optional real MLflow adapter test skipped when unavailable |

### 1.7 Verification, rollback, and handoff

- Gates: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, focused `tests/test_sourcing_anomaly_reproducibility_*.py`, then full `uv run pytest`; optional real MLflow adapter test requires the `ml` extra and is skipped/disclosed when unavailable.
- Actual tracked run evidence requires an activated `004` evaluation for at least one D-04-approved use case plus `001`/`002`/`004` implementations. Until then, the committed tracking record states closure/pending activation according to the recorded gate state; no fabricated run identifiers.
- **Rollback:** delete `anomaly_reproducibility` package/CLI flag/tests, revert `params.yaml` to the original comment-only file, remove `mlflow` from the optional `ml` extra and lockfile, remove tracking record/evidence; no schema, data, runtime, or DVC changes to reverse.
- **Handoff:** The tracking record and evaluation report provide supporting evidence for any separate human decision on operational ML integration; DVC remains deferred, and `005` never authorizes integration.

---

## 2. Resolved Plan Questions

| Question | Decision |
|---|---|
| Where does reproducibility/tracking logic live? | New offline package `src/app/modules/sourcing/anomaly_reproducibility/` with lazy MLflow adapter; minimal opt-in `--track` hook in `evaluation/ml/evaluate_anomalies.py`; `004` evaluation logic untouched |
| Where is the MLflow store? | Git-ignored local file store `mlruns/`; no server/remote URI; adapter rejects non-local schemes |
| How is `params.yaml` governed? | `params.yaml` populated with `isolation_forest.n_estimators` and `isolation_forest.contamination`; canonical and read-only for `004`; other settings remain in `004` config |
| How is activation enforced? | Tracked mode only logs when result envelopes include at least one D-04-approved use case; otherwise closure and no run/MLflow access |
| What happens on tracking failure? | Fail closed, sanitized nonzero diagnostic, attempt incomplete-run cleanup, no successful run ID reported; untracked mode unaffected |
| Which dependency group? | Add `mlflow` to existing optional `ml` extra and lockfile only; never runtime dependencies/imports |
| Is DVC touched? | No DVC init/remotes/stages/scaffold changes; deferred per D-06 |

---

## 3. Implementation Constraints

1. Do not modify `004` evaluation logic, metrics, threshold, model, or report rendering; only add the opt-in entrypoint hook and reproducibility package.
2. `params.yaml` is canonical for Isolation Forest hyperparameters; no duplicate hyperparameter block in evaluation config; no silent defaults.
3. MLflow dependency is optional `ml` extra only; adapter imports it lazily; default tests use fake tracker.
4. Local file-backed store only; no tracking server, remote artifacts, network calls, credentials, or raw config dumps.
5. No model binaries or Model Registry; only report artifact plus metadata.
6. Tracking failure must fail closed and not present a partial run as complete; untracked evaluation remains MLflow-free and unchanged.
7. Do not touch DVC scaffolding, runtime API/worker/schema, operational tables, jobs, signals, or existing M1–M3 behavior.
8. No label-based hyperparameter tuning or operational ML integration; synthetic-data limitation remains explicit.

---

## 4. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| `params.yaml` drifts from `004` expectations | Single canonical contract, populated values + strict 004 loader validation, tests for every invalid shape |
| MLflow enters runtime path accidentally | Separate offline package with lazy import; runtime/static dependency boundary tests; optional `ml` extra only |
| Remote/server store or secrets logged | Local-path guard rejecting URI schemes; sanitized diagnostics; tests assert no remote config/credentials and synthetic-only content |
| Incomplete run shown as successful | Cleanup/mark failed incomplete run and fail closed nonzero; no run ID on failure |
| Activation mismatch (tracking when no use case approved) | Activation predicate on approved result envelopes; closure tests; no MLflow/store access in closure |
| Tracking changes evaluation evidence | Adapter only consumes computed result/report; tracked-vs-untracked parity test asserts identical metrics/verdicts/report content |
| Dependency/lockfile scope expands runtime | `mlflow` only in optional `ml` extra; dependency-scope checks; no runtime imports |
| 005 blocked until 004/D-04 active | Tests use fixtures/fake tracker; committed tracking record documents closure/pending state until real run prerequisite exists |

---

## 5. Approval

**Feature spec:** Approved — 2026-12-15 by the project owner.  
**Feature plan:** Approved — 2026-12-15 by the project owner.  
**Feature tasks:** Approved — see [`tasks.md`](tasks.md); approved 2026-12-15.  
**Implementation authorization:** Not granted — awaiting explicit execution authorization.
