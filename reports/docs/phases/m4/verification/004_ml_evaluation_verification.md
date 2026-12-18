# Stage 4 - ML Candidate Evaluation Against Deterministic Baselines (`004`) Verification Evidence

**Date:** 2026-12-17  
**Status:** **Passed (2026-12-17)** - Stage 4 evaluation, report, and verification complete; two pre-existing database-fixture errors are recorded separately below.  
**Governing artifacts:** [`spec.md`](../004-ml-evaluation/spec.md), [`plan.md`](../004-ml-evaluation/plan.md), [`tasks.md`](../004-ml-evaluation/tasks.md) (all approved 2026-12-15).  
**Gate record:** [`d04_approval.json`](../004-ml-evaluation/d04_approval.json) - recorded decision `owner-decision-2026-12-17-d04` (2026-12-17), approving `price_deviation`, `lead_time`, `response_time`.  
**Report:** [`evaluation_report.md`](../004-ml-evaluation/evaluation_report.md).

## 1. Environment and Authorization

- Repository root: `C:\Users\sebas\Desktop\ai-business-operations-platform`
- Python: 3.11.13 (`.venv`), pytest 9.2.0; `scikit-learn` 1.9.1 installed into the local
  `.venv` only from the existing optional `ml` extra (`uv pip install scikit-learn`).
- Stage 4 implementation and sequencing interpretation were approved for this execution.
- Commit, amend, and push were not authorized and were not performed.
- `params.yaml` now holds the canonical Isolation Forest hyperparameters consumed read-only
  by `004`: `n_estimators: 100`, `contamination: "auto"`.
- D-04 gate state at verification time: recorded, all three use cases approved.

## 2. Static Quality Gates

| Check | Command | Observed result |
|---|---|---|
| Lint | `.\.venv\Scripts\ruff.exe check src tests evaluation` | PASS - All checks passed! |
| Format | `.\.venv\Scripts\ruff.exe format --check src tests evaluation` | PASS - 315 files already formatted |
| Strict typing | `.\.venv\Scripts\mypy.exe src tests` | PASS - Success: no issues found in 313 source files |

`pyproject.toml` was not modified for Stage 4; no runtime dependencies were added.
`scikit-learn` remains in the optional `ml` extra; `dvc` was not added to any dependency
group and remains deferred. (`005-ml-reproducibility` later added `mlflow` to the optional
`ml` extra only and updated `uv.lock`; runtime dependencies remain unchanged.)

## 3. Focused Evaluation Test Evidence

Command:

```text
.\.venv\Scripts\python.exe -m pytest tests/test_sourcing_anomaly_evaluation_config.py tests/test_sourcing_anomaly_evaluation_dataset.py tests/test_sourcing_anomaly_evaluation_metrics.py tests/test_sourcing_anomaly_evaluation_protocol.py -q --no-cov
```

Observed: **189 collected cases passed in 4.69s** (27 config test functions, 23 dataset
test functions, 16 metric test functions, 25 protocol test functions; parameterized cases
expand to 189). The optional scikit-learn adapter test ran and passed because the local
`.venv` has the `ml` extra installed; no evaluation test was skipped.

| File | Result | Covers |
|---|---|---|
| `tests/test_sourcing_anomaly_evaluation_config.py` | Passed | FR-ML-01/02/04/06/16/18; AC-01, AC-08: shipped/custom config, missing/malformed/duplicate YAML, field type/range/unknown/missing failures, canonical `params.yaml` hyperparameters and contamination normalization, recorded/absent/empty/subset/malformed D-04 gate states, sanitized diagnostics without raw values |
| `tests/test_sourcing_anomaly_evaluation_dataset.py` | Passed | FR-ML-02/03/07/08/09; AC-02, AC-04: shipped synthetic dataset/manifest identity, focused eligibility fixture for cancelled/unlinked/ambiguous/missing-input/zero-quote/currency-mismatch exclusions, measurable eligibility counts, label alignment and ineligible-label isolation, malformed CSV/manifest and unmatched/duplicate label failures, no DB/network imports |
| `tests/test_sourcing_anomaly_evaluation_metrics.py` | Passed | FR-ML-10/11/12/13; AC-05, AC-06: confusion counts, exact Decimal precision/recall/F1, zero-denominator undefined metrics, exact `>= 5 pp` F1 uplift boundary, precision/recall boundaries, undefined fail-closed threshold |
| `tests/test_sourcing_anomaly_evaluation_protocol.py` | Passed | FR-ML-01-18; AC-01-AC-10: controlled 13-month fixture, rolling detection month, fit rows restricted to trailing history and label-free, matched-set scoring, `CLEARS_THRESHOLD`/`DOES_NOT_CLEAR_THRESHOLD`/`NOT_EVALUATED` transitions, gate closure with no training/scoring, missing-model/params and prediction-misalignment fail-closed errors, authoritative `002` baseline delegation, deterministic identical reruns and report content, CLI closure without sklearn/params, CLI fixture evaluation with injected fake model, sanitized failures, optional real Isolation Forest adapter, runtime non-import and no-side-effect checks |

## 4. Full Regression Suite

Command:

```text
.\.venv\Scripts\python.exe -m pytest -q
```

Observed: **1312 passed, 330 skipped, 1 deselected, 6 warnings, 2 errors in 96.55s**;
total coverage **81.58%** (required floor 70%).

- The 1 deselected test is the pre-existing `qualification` marker excluded by project
  pytest `addopts` (`-m 'not qualification'`).
- 330 skipped tests are pre-existing environment-gated suites (PostgreSQL/DB-gated tests)
  because no local PostgreSQL test database was reachable. Configuring
  `BOPF_TEST_DATABASE_URL` for the local test database still failed with a connection
  timeout; leaving it unset causes DB-backed fixtures to fail setup.
- The 2 errors are fixture setup errors in `tests/test_sourcing_analytics_registration.py`:
  the `sourcing_engine` fixture requires a reachable PostgreSQL test database and raises
  `KeyError` when `BOPF_TEST_DATABASE_URL` is unset (or connection timeout when set). They
  are unrelated to Stage 4 files and occurred before the Stage 4 tests (which all passed).
- No Stage 4 test failed, skipped, or errored.

## 5. Evaluation Execution and Report Evidence

Command (exit 0):

```text
.\.venv\Scripts\python.exe evaluation/ml/evaluate_anomalies.py --config config/anomaly_evaluation.yaml --gate reports/docs/phases/m4/004-ml-evaluation/d04_approval.json --catalog config/anomaly_thresholds.yaml --params params.yaml --dataset-dir data/synthetic/generated --manifest data/synthetic/manifest.json --report reports/docs/phases/m4/004-ml-evaluation/evaluation_report.md
```

Report records: gate `owner-decision-2026-12-17-d04`; dataset `synthetic-m4-reference`;
manifest hash `sha256:8fe19f9483bc101b45066011756619c0ab8c2cca1c44e05ccbb980b45174ef50`;
evaluation/feature-contract versions `1.0.0`; seed `20261217`; baseline detection
`1.0.0+1.0.0+fd5909d02ee7`; candidate `isolation_forest` with `n_estimators=100`,
`contamination=auto`; synthetic-data limitation and no-operational-integration caveats.

| Use case | Evaluated period (months) | Matched | Exclusions (`INSUFFICIENT_DATA` / ineligible) | Baseline P/R/F1 | Candidate P/R/F1 | F1 uplift | Outcome |
|---|---|---|---|---|---|---|---|
| `price_deviation` | 2026-06-01 to 2026-11-01 (6) | 67 | 0 / 221 | 1.0000 / 0.7778 / 0.8750 | 0.3000 / 1.0000 / 0.4615 | -0.4135 | `DOES_NOT_CLEAR_THRESHOLD` |
| `lead_time` | 2026-06-01 to 2026-11-01 (6) | 141 | 0 / 39 | 0.8571 / 0.4615 / 0.6000 | 0.2708 / 1.0000 / 0.4262 | -0.1738 | `DOES_NOT_CLEAR_THRESHOLD` |
| `response_time` | 2026-06-01 to 2026-11-01 (6) | 194 | 0 / 0 | 1.0000 / 0.5882 / 0.7407 | 0.2833 / 1.0000 / 0.4416 | -0.2992 | `DOES_NOT_CLEAR_THRESHOLD` |

All three approved use cases are evaluated and produce result envelopes. None clears the
approved D-05 threshold on the synthetic dataset, so deterministic baselines remain the
operational output; no ML integration is authorized.

## 6. Acceptance Criteria Mapping

| AC | Status | Evidence |
|---|---|---|
| AC-01 only D-04-approved use cases; no approval closure with no training/scoring | Pass | config/gate tests; protocol gate-closure tests; CLI closure test; report gate section |
| AC-02 consumes synthetic dataset/manifest and deterministic baseline without modifying them | Pass | dataset fixture and shipped-dataset tests; baseline adapter equality test; no-side-effect snapshot test |
| AC-03 Isolation Forest per approved use case, rolling 12-month fitting, no label leakage | Pass | protocol fit-row test (history only, disjoint from detection month, label-free); feature-builder test; optional sklearn adapter test |
| AC-04 same matched set; exclusions counted separately | Pass | protocol envelope test; dataset eligibility/exclusion tests; regenerated report exclusion counts |
| AC-05 precision/recall/F1 and confusion counts | Pass | metric tests; protocol baseline/candidate count assertions; report metrics |
| AC-06 exact threshold, undefined metrics fail closed | Pass | metric boundary tests; protocol undefined-metrics outcome test |
| AC-07 complete report per use case or closure | Pass | report fragment tests; closure report test; committed `evaluation_report.md` |
| AC-08 provenance and deterministic reruns | Pass | config/provenance tests; identical-rerun protocol test; report provenance table |
| AC-09 no operational side effects, runtime coupling, or secrets | Pass | static non-import and AST checks; dependency scope test; CLI no-extra-files test; no-side-effect filesystem snapshot |
| AC-10 fail-closed sanitized diagnostics/no partial artifact | Pass | config/dataset/protocol failure tests; CLI non-zero sanitized failure and report-write failure tests |
| AC-11 no regressions and quality gates pass | Pass with documented environment note | Ruff/format/Mypy pass; focused 189 passed; full suite 1312 passed with only pre-existing DB-fixture errors/skips noted above |

## 7. Scope Verification

`git status` / `git diff --stat` at verification time (changes intentionally uncommitted):

- Modified: `params.yaml` (+4 lines: canonical `isolation_forest` hyperparameters).
- New configuration: `config/anomaly_evaluation.yaml`.
- New evaluation package: `src/app/modules/sourcing/anomaly_evaluation/` (types, config,
  dataset, baseline, model, metrics, evaluator, report, `__init__`).
- New offline CLI: `evaluation/ml/evaluate_anomalies.py`.
- New Stage 4 tests: the four `tests/test_sourcing_anomaly_evaluation_*.py` files.
- New governance/evidence artifacts: `reports/docs/phases/m4/004-ml-evaluation/d04_approval.json`,
  `reports/docs/phases/m4/004-ml-evaluation/evaluation_report.md`, and this verification record.
- No runtime API/worker/module-registration, database schema/migration, dataset/manifest,
  `002`/`003`, KPI/SLA/analytics/reporting/ingestion, `pyproject.toml`, MLflow, DVC, or
  operational integration changes were made.
- Static search confirmed no source file under `src/app` outside the evaluation package
  references `anomaly_evaluation`.
- Evaluation sources have no top-level database, network, clock, subprocess, or tracking
  imports; scikit-learn is imported lazily only inside the optional adapter.

## 8. Limitations, Skips, and Residual Risks

- Evaluation uses only committed synthetic data and manifest labels; metrics are point
  estimates without confidence intervals and do not establish production performance.
- All three outcomes are `DOES_NOT_CLEAR_THRESHOLD`; the report is evidence for a separate
  human decision and does not activate ML.
- No reachable local PostgreSQL test database was available in the verification
  environment, so 330 environment-gated tests skipped and two pre-existing
  analytics-registration fixture setup errors occurred (connection timeout when
  `BOPF_TEST_DATABASE_URL` was set, `KeyError` when unset). Neither relates to Stage 4;
  focused evaluation tests and all non-DB-stage tests passed. A follow-up rerun of the
  database-gated tests requires the local PostgreSQL test database service.
- The qualification-marked test remains deselected by project configuration (pre-existing).
- No commit/push was performed; all Stage 4 artifacts remain in the working tree.

## 9. Rollback Note

Reverting Stage 4 requires removing the new `anomaly_evaluation` package, evaluation CLI,
evaluation config, four evaluation test files, D-04 gate record, report, and this
verification record, and restoring `params.yaml` to its prior content. No database
migration, runtime wiring, or data artifact requires rollback because none was changed.

---

*Gate status recorded per `.agents/workflows/validation.md`. All claims reflect commands
executed on 2026-12-17 in the local `.venv`.*
