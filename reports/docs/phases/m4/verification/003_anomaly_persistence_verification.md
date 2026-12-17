# Stage 3 - Anomaly Persistence, Detection Job & Signal API (`003`) Verification Evidence

**Date:** 2026-12-17  
**Status:** **Passed (2026-12-17)** - Stage 3 implementation and gate evidence recorded.  
**Governing artifacts:** [`spec.md`](../003-anomaly-persistence/spec.md), [`plan.md`](../003-anomaly-persistence/plan.md), [`tasks.md`](../003-anomaly-persistence/tasks.md) (all approved 2026-12-15).

## Execution Authorization

- Stage 3 implementation authorized: 2026-12-17 (scoped to Stage 3).
- Commit/push not authorized by this execution.
- Stage 4-7 remain conditional/not authorized; D-04 remains open.

## 1. Environment

- Repository root: `C:\Users\sebas\Desktop\ai-business-operations-platform`
- Python: 3.11.13 (`uv run`), Pytest 9.2.0, Alembic head `0009_sourcing_anomaly_signals`.
- `BOPF_TEST_DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5433/bopf_test`
  was set for all PostgreSQL-gated tests below; no PostgreSQL-gated test was skipped.

## 2. Static Quality Gates

| Check | Command | Observed result |
|---|---|---|
| Format | `uv run ruff format --check .` | PASS - 455 files already formatted |
| Lint | `uv run ruff check .` | PASS - All checks passed! |
| Strict typing | `uv run mypy src tests` | PASS - Success: no issues found in 300 source files |

## 3. Focused Test Evidence

Command:

```text
$env:BOPF_TEST_DATABASE_URL='postgresql+psycopg://postgres:postgres@127.0.0.1:5433/bopf_test'
uv run pytest tests/test_sourcing_anomaly_migration.py tests/test_sourcing_anomaly_store.py tests/test_sourcing_api_anomaly.py tests/test_sourcing_anomaly_handler.py tests/test_sourcing_anomaly_extraction.py tests/test_sourcing_anomaly_submission.py tests/test_sourcing_anomaly_config.py tests/test_sourcing_anomaly_engine.py tests/test_sourcing_anomaly_metrics.py tests/test_sourcing_migrations.py tests/test_sourcing_analytics_migration.py tests/test_persistence_migrations.py tests/test_database.py -q --no-cov
```

Observed: **343 passed** in 53.44s.

| File | Tests | Result | Covers |
|---|---:|---|---|
| `tests/test_sourcing_anomaly_migration.py` | 20 | Passed | AC-01-AC-04: exact columns/types/defaults, constraints/checks, pairing, natural-key uniqueness, method coexistence, indexes, explicit view columns, BI view-only grants/table denial, `0009` upgrade/downgrade/upgrade with prior-object preservation |
| `tests/test_sourcing_anomaly_extraction.py` | 57 | Passed | AC-06-AC-08: eligible mapping for `price_deviation`/`lead_time`/`response_time`, status/reconciliation/link/currency/date exclusions, warning eligibility, trailing 12-month + detection month window, category `None`/blank handling, origin fail-closed, UUID identity |
| `tests/test_sourcing_anomaly_store.py` | 14 | Passed | AC-02, AC-09, AC-10: full-row persistence/defaults, natural-key upsert preserving `signal_id`/`suppressed`, stale deletion scoped by month/method, zero-result deletion, method coexistence, rollback on failure, advisory-lock serialization, replay summary, UTC-aware `detected_at` |
| `tests/test_sourcing_anomaly_handler.py` | 23 | Passed | AC-05, AC-06, AC-08, AC-10, AC-11: registered handler behavior, all classifications across all three use cases via `002` engine, evidence lineage keys/no secrets, replay no-rewrite, malformed payload/catalog/contract mapping, SQLAlchemy transient mapping, unexpected permanent mapping |
| `tests/test_sourcing_anomaly_submission.py` | 28 | Passed | AC-11: month validation, namespaced key formula, `201`/replay semantics, `QUEUED` payload, actor scoping, foreign job-type rejection, blank/oversized input validation, no inline detection |
| `tests/test_sourcing_api_anomaly.py` | 54 | Passed | AC-05, AC-11-AC-13: `sourcing.read`/`sourcing.report` permissions, `201`/`200` responses and `Location`, fields/correlation, foreign-key `422`, input validation, pagination bounds/`has_more`, all filters, all-classifications default, deterministic order, empty page, sanitized errors |
| Stage 2 regression files (`config`, `engine`, `metrics`) | 93 | Passed | Deterministic baseline engine and catalog regression check |
| Touched inventory/migration tests (`test_sourcing_migrations.py`, `test_sourcing_analytics_migration.py`, `test_persistence_migrations.py`, `test_database.py`) | 54 | Passed | Head `0009`, table/view inventories, decimal precision, reversible full upgrade/downgrade |

## 4. Full Regression Suite

Command:

```text
$env:BOPF_TEST_DATABASE_URL='postgresql+psycopg://postgres:postgres@127.0.0.1:5433/bopf_test'
uv run pytest -q
```

Observed: **1455 passed, 1 deselected, 59 warnings in 308.13s (0:05:08)**.

- Coverage: **94.12%** (required floor 70%).
- The single deselected test is the pre-existing `qualification` marker excluded by project
  pytest addopts (`-m 'not qualification'`); it was not skipped due to this change.
- No PostgreSQL-gated tests were skipped because `BOPF_TEST_DATABASE_URL` was reachable.
- The one initially failing assertion (`test_submission_rejects_foreign_job_type_key_with_sanitized_422`)
  was a test over-assertion against the existing generic message; it now checks that no key,
  job ID, or job-type detail leaked. Existing route/view-surface contract tests were updated
  only for the two approved anomaly routes and the added `v_anomaly_signals` view.

## 5. Acceptance Criteria Mapping

| AC | Status | Evidence |
|---|---|---|
| AC-01 exact schema/checks/pairing/uniqueness | Pass | `test_sourcing_anomaly_migration.py`; migration `0009` |
| AC-02 `suppressed` default/exposed/no write path | Pass | migration/store/API tests; no suppression write route/service |
| AC-03 explicit BI view and view-only grants | Pass | `test_sourcing_anomaly_migration.py`; `test_m3_acceptance_e2e.py::test_bi_reader_isolation` |
| AC-04 reversible migration, no prior object change | Pass | migration rollback/upgrade tests; inventory tests |
| AC-05 registered worker handler, no inline execution | Pass | handler tests, submission tests, API tests, `module.py` registration |
| AC-06 one month, three use cases, all classifications | Pass | `test_sourcing_anomaly_handler.py` |
| AC-07 M3 eligibility parity | Pass | `test_sourcing_anomaly_extraction.py` |
| AC-08 lineage evidence, no secrets | Pass | handler/extraction/API tests |
| AC-09 atomic snapshot replacement, `signal_id`, stale delete, rollback | Pass | `test_sourcing_anomaly_store.py` |
| AC-10 replay idempotency and concurrent same-month safety | Pass | store/handler/submission/API tests |
| AC-11 `POST /anomaly-detections` permission/validation/response | Pass | submission/API tests; manifest route checks |
| AC-12 `GET /anomaly-signals` permission/pagination/filters/order/fields | Pass | API tests; manifest route checks |
| AC-13 sanitized `422`, empty no-match page | Pass | API tests |
| AC-14 no regression; quality gates pass | Pass | full suite 1455 passed, Ruff/Mypy clean |

## 6. Scope Verification

Changes reviewed with `git status` / `git diff --stat`:

- New migration: `database/migrations/versions/0009_sourcing_anomaly_signals.py`.
- New runtime package: `src/app/modules/sourcing/anomaly_runtime/` (`tables.py`,
  `extraction.py`, `store.py`, `handler.py`, `read_store.py`, `submission.py`, `__init__.py`).
- New schema/routes: `src/app/modules/sourcing/schemas/anomaly.py`,
  `src/app/modules/sourcing/api/anomaly_routes.py`.
- Additive wiring only: `module.py`, `router.py`, `services.py`.
- New Stage 3 tests plus existing migration inventory/route-surface/view-count expectations.
- No dependencies, permissions, roles, settings, infrastructure, startup DDL, ML code,
  exception-workflow fields, scheduler, n8n, UI, or changes to `002` pure modules/catalog,
  KPI/SLA/analytics/report/ingestion behavior were introduced.
- `bopf_bi_reader` table/schema access is denied; only `SELECT` on
  `analytics_sourcing.v_anomaly_signals` is granted (verified by migration tests).

## 7. Limitations, Skips, and Residual Risks

- The qualification-marked test remains deselected by project configuration (pre-existing).
- D-04 remains an open human decision; no ML work is authorized or implemented.
- No scheduler, automatic post-ingestion trigger, notification, suppression write path,
  or UI is part of this stage.
- Stage 4 `005` Task 1.1 (`params.yaml`) sequencing remains pending owner confirmation.
- Replay summary is keyed from persisted row evidence `job_id`; rows without a matching
  `job_id` in the month/method are not treated as a same-job replay.

## 8. Rollback Note

Reverting the Stage 3 change requires removing the new runtime/schema/routes/tests/migration
and restoring the additive wiring and test-expectation changes. The migration downgrade to
`0008_report_validation_correlation` drops the view and table and restores prior grants
without altering prior objects.

---

*Gate status recorded per `.agents/workflows/validation.md`. All claims reflect commands executed on 2026-12-17.*
