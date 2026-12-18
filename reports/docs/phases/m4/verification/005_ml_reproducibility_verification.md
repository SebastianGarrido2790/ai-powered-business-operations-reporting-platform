# Stage 5 — ML Experiment Tracking and Reproducibility Tooling (`005`) Verification Evidence

**Date:** 2026-12-17  
**Status:** **Passed (2026-12-17)** — canonical `params.yaml`, optional MLflow tracking adapter, opt-in CLI mode, tests, tracked run, and tracking record complete; two pre-existing database-fixture errors remain environment-only.  
**Governing artifacts:** [`spec.md`](../005-ml-reproducibility/spec.md), [`plan.md`](../005-ml-reproducibility/plan.md), [`tasks.md`](../005-ml-reproducibility/tasks.md) (all approved 2026-12-15).  
**Tracking record:** [`tracking_record.md`](../005-ml-reproducibility/tracking_record.md) — activated run `384f6c70160044c6af6cc68be2a6fbf1`.  
**Upstream evidence:** [`evaluation_report.md`](../004-ml-evaluation/evaluation_report.md), [`d04_approval.json`](../004-ml-evaluation/d04_approval.json), [`004_ml_evaluation_verification.md`](004_ml_evaluation_verification.md).

## 1. Environment and Authorization

- Repository root: `C:\Users\sebas\Desktop\ai-business-operations-platform`
- Python: 3.11.13 (`.venv`), pytest 9.2.0; `mlflow` 3.18.2 installed in the local `.venv` as the optional `ml` extra added to `pyproject.toml` and `uv.lock`.
- Stage 5 activation: `004` evaluated all three D-04-approved use cases (`price_deviation`, `lead_time`, `response_time`) under gate `owner-decision-2026-12-17-d04` (2026-12-17), satisfying the activation prerequisite.
- Commit, amend, and push were not authorized and were not performed.
- DVC was not initialized, configured, or executed.

## 2. Static Quality Gates

| Check | Command | Observed result |
|---|---|---|
| Lint | `.\.venv\Scripts\ruff.exe check src tests evaluation` | PASS — All checks passed! |
| Format | `.\.venv\Scripts\ruff.exe format --check src tests evaluation` | PASS — 319 files already formatted |
| Strict typing | `.\.venv\Scripts\mypy.exe src tests` | PASS — Success: no issues found in 317 source files |
| Lock consistency | `uv lock --check` | PASS — Resolved 195 packages in 2ms |

## 3. Focused Test Evidence

Command:

```text
.\.venv\Scripts\python.exe -m pytest tests/test_sourcing_anomaly_evaluation_protocol.py tests/test_sourcing_anomaly_reproducibility_params.py tests/test_sourcing_anomaly_reproducibility_tracking.py -q --no-cov -p no:cacheprovider
```

Observed: **100 passed in 12.04s** (Stage 5 reproducibility params/tracking suites plus the amended Stage 4 evaluation-protocol suite). The optional real MLflow adapter test ran and passed; no Stage 5 test was skipped.

| File | Result | Covers |
|---|---|---|
| `tests/test_sourcing_anomaly_reproducibility_params.py` | Passed | FR-RP-04/05/15; AC-02, AC-09, AC-10: shipped `params.yaml` only canonical values/types; read-only loader consumption; evaluation config rejects duplicate hyperparameter keys/fields/sources; missing/malformed/duplicate/unknown/incomplete/invalid params and contamination fail closed with sanitized diagnostics; `mlflow` only in optional `ml` extra, no runtime addition, no DVC dependency, lockfile contains MLflow and no DVC |
| `tests/test_sourcing_anomaly_reproducibility_tracking.py` | Passed | FR-RP-01–03, 06–17; AC-01, AC-03–AC-08, AC-10: activation requires recorded gate plus evaluated approved result; unrecorded/empty/not-evaluated closure; immutable request/result; local store path acceptance/rejection of remote URIs/UNC/existing file; fake MLflow adapter logs complete params/tags/metrics/provenance/report artifact and explicit undefined status without fabricated values; missing dependency and every logging/finalization failure mark run failed or delete fallback with sanitized error and no run ID; CLI untracked/report-file/closure behavior; tracked-vs-untracked report parity; lazy import/static boundary/no-side-effect checks; ignored local store; optional real MLflow run metadata/artifact test |
| `tests/test_sourcing_anomaly_evaluation_protocol.py` | Passed | Existing Stage 4 protocol suite amended only for Stage 5 boundaries: offline reproducibility package may consume evaluation result types; `mlflow` is permitted in optional `ml` extra (still forbidden in runtime); no Stage 4 tests regressed |

`tests/test_sourcing_anomaly_reproducibility_tracking.py` proves that default untracked CLI execution does not construct a tracker, and static/AST/subprocess checks prove importing the reproducibility package does not import MLflow and runtime/evaluation sources outside the offline reproducibility package do not reference it.

## 4. Full Regression Suite

Command:

```text
.\.venv\Scripts\python.exe -m pytest -q
```

Observed: **1387 passed, 330 skipped, 1 deselected, 6 warnings, 2 errors in 127.32s**; total coverage **81.84%** (required floor 70%).

- The 1 deselected test is the pre-existing `qualification` marker excluded by project pytest `addopts` (`-m 'not qualification'`).
- 330 skipped tests are pre-existing environment-gated database/PostgreSQL suites because no local PostgreSQL test database was reachable.
- The 2 errors are pre-existing fixture setup errors in `tests/test_sourcing_analytics_registration.py`: the `sourcing_engine` fixture requires a reachable PostgreSQL test database and raises `KeyError` when `BOPF_TEST_DATABASE_URL` is unset (connection timeout when configured). They are unrelated to Stage 5 files.
- No Stage 4 or Stage 5 test failed, skipped, or errored.

## 5. Tracked Execution Evidence

Command (exit 0):

```text
.\.venv\Scripts\python.exe evaluation/ml/evaluate_anomalies.py --config config/anomaly_evaluation.yaml --gate reports/docs/phases/m4/004-ml-evaluation/d04_approval.json --catalog config/anomaly_thresholds.yaml --params params.yaml --dataset-dir data/synthetic/generated --manifest data/synthetic/manifest.json --report reports/docs/phases/m4/004-ml-evaluation/evaluation_report.md --track
```

Observed output: `MLflow run ID: 384f6c70160044c6af6cc68be2a6fbf1`. The report file SHA-256 before and after tracking was unchanged (`D3CEBFAABB4DC482E159A3DEAA2B16ECF3FDA2F4443EE3787D3B16F5CBD8730F`).

Independent local-store inspection of run `384f6c70160044c6af6cc68be2a6fbf1`:

- Status `FINISHED`; experiment `sourcing-anomaly-evaluation` (ID `399086846535624172`); local file store `mlruns/` at repository root, covered by existing `.gitignore` rule `mlruns/`.
- 12 logged params and 57 numeric metrics; per-use-case tags record outcomes, periods, counts, threshold checks, and defined/undefined status; all three outcome tags are `DOES_NOT_CLEAR_THRESHOLD`.
- Artifact listing contains only `evaluation_report.md`, readable and identical to the committed report.
- No `models/` directory, model binaries, registered models, or model versions were created; no secrets, real data, or operational identifiers were logged.
- MLflow 3.18.2's local file-store opt-out (`MLFLOW_ALLOW_FILE_STORE=true`) is set by the adapter's lazy import path; only a validated local filesystem path is configured via its `file://` URI form.

## 6. Acceptance Criteria Mapping

| AC | Status | Evidence |
|---|---|---|
| AC-01 activates only when `004` evaluates ≥1 D-04-approved use case; closure otherwise | Pass | Activation/closure unit tests; CLI closure test with no tracker/MLflow/store access; actual tracked run for all three approved use cases; tracking record |
| AC-02 canonical `params.yaml`; missing/unknown/invalid/duplicate fail closed | Pass | Params contract tests; `004` config loader rejection tests; read-only consumption test; actual run logs `n_estimators=100`, `contamination=auto` |
| AC-03 opt-in tracked mode; untracked MLflow-free and unchanged | Pass | CLI parity test with fake tracker only on `--track`; lazy-import/static/subprocess checks; report hash unchanged |
| AC-04 one local file-backed MLflow run with parameters/provenance, no server/remote store | Pass | Local-store guard tests; fake adapter call sequence; real adapter test; actual run inspection in `mlruns/` |
| AC-05 every §4 per-use-case field logged | Pass | Fake adapter assertions for defined and undefined metrics; optional real MLflow test; actual run tags/metrics inspection |
| AC-06 report artifact logged, run ID exposed, no model binaries/registry | Pass | Adapter artifact assertions; CLI printed run ID; real artifact download/read test; no `models/`, no registry calls; actual run artifact inspection |
| AC-07 tracking/unavailable/misconfigured failure fails closed sanitized, no partial success | Pass | Missing dependency test; fail-on injection for start/log/end with failed marking and delete fallback; missing run ID test; sanitized CLI exit 2 with no run ID |
| AC-08 tracked vs untracked identical metrics/verdicts/report content | Pass | CLI tracked/untracked parity test; adapter consumes computed result/report only; report hash unchanged during actual tracked run |
| AC-09 DVC untouched/deferred | Pass | No DVC dependency/import/lockfile entry; `git diff -- dvc.yaml .dvc .gitignore` empty; tracking record states deferral |
| AC-10 MLflow optional ML/development-only; no runtime/operational changes/secrets; stores ignored | Pass | Dependency-scope tests; static AST/subprocess boundary checks; runtime and evaluation non-reference scans; git status confirms only approved files; `mlruns/`/`mlflow.db` ignored |
| AC-11 no regressions and quality gates pass | Pass with documented environment note | Ruff/format/Mypy/uv lock pass; focused 100 passed; full suite 1387 passed with only pre-existing DB-fixture errors/skips noted above |

## 7. Scope Verification

`git status --short` / `git diff --stat` at verification time (all changes intentionally uncommitted):

- Modified: `params.yaml` (+4 lines: canonical `isolation_forest` section); `pyproject.toml` (+1 line: `mlflow>=3.0` in optional `ml` extra only); `uv.lock` (MLflow and its transitive dependencies resolved).
- New offline reproducibility package: `src/app/modules/sourcing/anomaly_reproducibility/__init__.py`, `tracking.py`.
- Modified existing offline entrypoint: `evaluation/ml/evaluate_anomalies.py` (minimal `--track` opt-in hook; evaluation logic/report rendering unchanged).
- New Stage 5 tests: `tests/test_sourcing_anomaly_reproducibility_params.py`, `tests/test_sourcing_anomaly_reproducibility_tracking.py`; amended Stage 4 boundary assertions in `tests/test_sourcing_anomaly_evaluation_protocol.py`.
- Stage 4 uncommitted artifacts remain as previously verified (`config/anomaly_evaluation.yaml`, `anomaly_evaluation` package, Stage 4 tests, `d04_approval.json`, `evaluation_report.md`, `004_ml_evaluation_verification.md`).
- New governance/evidence artifacts: `reports/docs/phases/m4/005-ml-reproducibility/tracking_record.md` and this verification record.
- No changes to runtime API/worker/module registration, database schema/migrations, `001` dataset/manifest, `002` baseline/catalog, `003` persistence/API/view, KPI/SLA/analytics/report/ingestion behavior, signal emission, `dvc.yaml`, `.dvc`, or `.gitignore`.

## 8. Limitations, Skips, and Residual Risks

- `params.yaml` hyperparameters are fixed for this stage; changing them requires an explicit versioned edit, not tuning on evaluation labels.
- Local `mlruns/` is development evidence only, Git-ignored, not backed up, and not authoritative business state. No tracking server, remote store, or DVC is configured.
- Synthetic reference data only; metrics are point estimates and do not establish production performance.
- All three tracked outcomes are `DOES_NOT_CLEAR_THRESHOLD`; deterministic baselines remain the operational output and no ML integration is authorized or implemented.
- No reachable local PostgreSQL test database was available: 330 database-gated tests skipped and two pre-existing analytics-registration fixture setup errors occurred. Neither relates to Stage 5; all focused and remaining full-suite tests passed.
- The qualification-marked test remains deselected by project configuration (pre-existing).
- No commit/push was performed; all Stage 4 and Stage 5 artifacts remain in the working tree.

## 9. Rollback Note

Reverting Stage 5 requires removing `src/app/modules/sourcing/anomaly_reproducibility/`, the `--track` hook in `evaluation/ml/evaluate_anomalies.py`, the two reproducibility test files, `tracking_record.md`, and this verification record; reverting the Stage 4 test amendments; restoring `params.yaml` to its original comment-only content; removing `mlflow` from the optional `ml` extra and restoring `uv.lock`; and deleting the local Git-ignored `mlruns/` store if desired. No runtime, schema, dataset, DVC, or operational rollback is required because none was changed.

---

*Gate status recorded per `.agents/workflows/validation.md`. All results reflect commands executed on 2026-12-17 in the local `.venv`.*
