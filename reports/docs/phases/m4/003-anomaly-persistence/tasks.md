# 003 — Anomaly Persistence, Detection Job, and Signal API: Tasks

**Status:** Approved — feature tasks approved by the project owner 2026-12-15; implemented for M4 Stage 3 on 2026-12-17  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-15) · [`plan.md`](plan.md)  
**Phase stage:** Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D03 (approved — Batch 1); M4-D02/D-02.1 and SDD `002` consumed by the detection handler

---

## Prerequisites and Ordering

- Spec approved 2026-12-15; plan approved and explicit implementation authorization issued before implementation starts.
- `002` implementation must be available (engine, domain types, threshold loader, catalog) before handler tasks execute.
- Dependency spine: `1.1 → 1.2`; `1.1 → 1.3 → 2.1 → 2.2`; `1.3, 2.1 → 3.1 → 3.2`; `3.1 → 3.3 → 3.4`; `1.3, 3.1 → 3.5`; `3.5 → 3.6`; `1.1 → 4.1 → 4.2 → 4.3 → 4.4`; `3.4, 3.6, 4.4 → 5.1 → 5.2 → 5.3 → 5.4`.
- Tasks within a phase may run in parallel only where dependencies allow; tests follow the code they cover.

---

## Phase 1 — Schema, View, and Metadata

### Task 1.1 — Create migration `0009_sourcing_anomaly_signals`
- **Objective:** Persist anomaly signals authoritatively and expose the BI read view with least-privilege grants.
- **Covers:** FR-AP-01, FR-AP-02, FR-AP-03, FR-AP-04, FR-AP-05, FR-AP-06, FR-AP-07; AC-01–AC-04.
- **Scope:** Hand-written reversible migration from `0008_report_validation_correlation`: create `sourcing.anomaly_signals` with exact D-03 columns, enum checks, use-case/entity pairing, first-day period check, non-blank method/version, natural-key uniqueness, `signal_id`/`detected_at`/`suppressed` defaults, and filter/order indexes; create `analytics_sourcing.v_anomaly_signals` with explicit columns; revoke BI role access on the table and grant SELECT on the view only; downgrade revokes/drops view and table without touching prior objects.
- **Files:** `database/migrations/versions/0009_sourcing_anomaly_signals.py`.
- **Depends on:** none.
- **Done when:** Upgrade/downgrade/upgrade succeeds; schema matches spec §4.1; BI role can read view and cannot read table; no existing object changes.
- **Validation:** Migration tests in Task 1.2.

### Task 1.2 — Test migration, view, and grants; update inventory tests
- **Objective:** Lock schema contract, BI least privilege, reversibility, and migration head expectations.
- **Covers:** FR-AP-01–07; AC-01–AC-04.
- **Scope:** Add PostgreSQL-gated tests for columns/types/checks/pairing/uniqueness, view columns, BI view-only access, downgrade reversibility; update `tests/test_sourcing_analytics_migration.py` head/view inventory expectations for `0009`/`v_anomaly_signals`.
- **Files:** `tests/test_sourcing_anomaly_migration.py` (new), `tests/test_sourcing_analytics_migration.py` (inventory/head updates only).
- **Depends on:** 1.1.
- **Done when:** All schema/grant/reversibility tests pass with `BOPF_TEST_DATABASE_URL`; skipped tests are reported in evidence.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_migration.py tests/test_sourcing_analytics_migration.py`.

### Task 1.3 — Add table metadata mirror
- **Objective:** Provide SQLAlchemy Core table metadata for runtime queries without schema creation.
- **Covers:** FR-AP-01, FR-AP-06; AC-01.
- **Scope:** Mirror `sourcing.anomaly_signals` columns/indexes in `anomaly_runtime/tables.py`; no `create_all()`.
- **Files:** `src/app/modules/sourcing/anomaly_runtime/tables.py`, `src/app/modules/sourcing/anomaly_runtime/__init__.py`.
- **Depends on:** 1.1.
- **Done when:** Table metadata matches migration column names/types and is importable.
- **Validation:** Type check; used by Tasks 2.1 and 3.1 tests.

---

## Phase 2 — Curated Extraction

### Task 2.1 — Implement curated extraction for the three use cases
- **Objective:** Convert eligible curated snapshot rows into `002` observation records with supplier category and origin provenance.
- **Covers:** FR-AP-09, FR-AP-10, FR-AP-12; AC-06–AC-08.
- **Scope:** Use `read_curated_inputs` and `kpi.facts`/status enums per plan §1.3: price deviation (non-cancelled linked PO with unique matching confirmed eligible quote, valid currency), lead time (eligible confirmed delivery linked to PO with committed/ordered dates), response time (eligible confirmed quote linked to existing requisition with computable response days); map category and `origin_source_id`; exclude ineligible/unresolvable rows; no formula or threshold logic.
- **Files:** `src/app/modules/sourcing/anomaly_runtime/extraction.py`.
- **Depends on:** 1.3, `002` implementation.
- **Done when:** Extraction yields typed `002` observations and lineage only for eligible records; missing category remains `None`.
- **Validation:** Tests in Task 2.2.

### Task 2.2 — Test extraction eligibility and mapping
- **Objective:** Verify M3 eligibility parity and observation/lineage mapping.
- **Covers:** FR-AP-10, FR-AP-12; AC-07, AC-08.
- **Scope:** Cover cancelled/unlinked/ambiguous/thin/missing-input/currency-invalid/quarantined cases excluded per use case; eligible cases map all observation fields, category, and origin source; no fabricated defaults.
- **Files:** `tests/test_sourcing_anomaly_extraction.py`.
- **Depends on:** 2.1.
- **Done when:** All extraction tests pass using in-memory/SQLAlchemy fixtures without requiring a network.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_extraction.py`.

---

## Phase 3 — Detection Worker, Persistence, and Submission

### Task 3.1 — Implement transactionally consistent signal store
- **Objective:** Replace one month/method snapshot atomically with idempotent replay support.
- **Covers:** FR-AP-03, FR-AP-04, FR-AP-11, FR-AP-13, FR-AP-14, FR-AP-15, FR-AP-16; AC-02, AC-06, AC-08–AC-10.
- **Scope:** In one transaction: advisory xact lock keyed to `(detection_period, detection_method)`, natural-key upsert preserving `signal_id`/`suppressed`, stale deletion per month/method, rollback on failure; set `detected_at` and default `suppressed=false`; read prior summary for a job ID from month/method rows' evidence for replay no-rewrite.
- **Files:** `src/app/modules/sourcing/anomaly_runtime/store.py`.
- **Depends on:** 1.3.
- **Done when:** Replacement, stale deletion, zero-result deletion, method coexistence, rollback, and lock serialization behave per plan §1.4.
- **Validation:** Tests in Task 3.2.

### Task 3.2 — Test store replacement, rollback, concurrency, and replay
- **Objective:** Prove snapshot consistency and duplicate tolerance.
- **Covers:** FR-AP-13–16; AC-09, AC-10.
- **Scope:** PostgreSQL-gated tests for `signal_id` preservation, stale deletion, zero-result deletion, method coexistence, failure rollback, concurrent same-month jobs yielding one complete snapshot, replay summary detection; unit tests where feasible.
- **Files:** `tests/test_sourcing_anomaly_store.py`.
- **Depends on:** 3.1.
- **Done when:** All store behavior tests pass or PostgreSQL-gated skips are reported.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_store.py`.

### Task 3.3 — Implement `sourcing.anomaly_detection` handler and register it
- **Objective:** Execute one month of detection asynchronously for all three use cases using `002`.
- **Covers:** FR-AP-08, FR-AP-09, FR-AP-11, FR-AP-12, FR-AP-14, FR-AP-16, FR-AP-17; AC-05, AC-06, AC-08, AC-10.
- **Scope:** Validate payload (`detection_period` first-day month, submitted_by), resolve month, load threshold catalog, extract snapshot, invoke `002` engine per use case, assemble rows/evidence with `job_id`/`correlation_id`/`origin_source_id`/observed metric, call store replacement, return recorded/summary counts, map failures per plan §1.4, log sanitized job/correlation/period/counts/outcome; register in `module.py::register_job_handlers` as `sourcing.anomaly_detection`.
- **Files:** `src/app/modules/sourcing/anomaly_runtime/handler.py`, `src/app/modules/sourcing/anomaly_runtime/__init__.py`, `src/app/modules/sourcing/module.py`.
- **Depends on:** 2.1, 3.1.
- **Done when:** Handler runs outside API, persists all classifications with evidence, replays safely, and maps failures to permanent/transient errors.
- **Validation:** Tests in Task 3.4.

### Task 3.4 — Test handler behavior and error mapping
- **Objective:** Lock engine integration, persistence output, replay, and sanitized failures.
- **Covers:** FR-AP-08, FR-AP-09, FR-AP-11, FR-AP-12, FR-AP-14, FR-AP-17; AC-05, AC-06, AC-08, AC-10.
- **Scope:** Test malformed payload/invalid period, catalog failure, contract error, database failure rollback, unexpected error, three-use-case invocation, all classifications persisted, evidence lineage fields, replay no-rewrite, registration presence.
- **Files:** `tests/test_sourcing_anomaly_handler.py`.
- **Depends on:** 3.3.
- **Done when:** All handler tests pass with no secrets/raw config in errors or logs.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_handler.py`.

### Task 3.5 — Implement idempotent submission service and wiring
- **Objective:** Create one persistent queued detection job per caller/idempotency key.
- **Covers:** FR-AP-18, FR-AP-19, FR-AP-20; AC-11.
- **Scope:** Validate `submitted_by`, key 1–255, `detection_period` `YYYY-MM`; namespaced key `sourcing.anomaly_detection:<sha256>`; replay returns existing job if same type and rejects other job types; payload stores submitted_by, first-day period, nonce; extend `SourcingServices` with anomaly read store and submission service; do not execute inline.
- **Files:** `src/app/modules/sourcing/anomaly_runtime/submission.py`, `src/app/modules/sourcing/services.py`.
- **Depends on:** 3.1.
- **Done when:** New submission creates `QUEUED` job, replay returns `created=false`, foreign keys rejected with sanitized error.
- **Validation:** Tests in Task 3.6.

### Task 3.6 — Test submission service
- **Objective:** Verify idempotency namespacing, validation, and job creation contract.
- **Covers:** FR-AP-18–20; AC-11.
- **Scope:** Test valid creation, same-key replay, cross-actor isolation, foreign job-type key rejection, blank/oversized key, invalid month/year, correlation ID persistence, `QUEUED` status, no inline execution.
- **Files:** `tests/test_sourcing_anomaly_submission.py`.
- **Depends on:** 3.5.
- **Done when:** All submission tests pass.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_submission.py`.

---

## Phase 4 — Read and Submission API

### Task 4.1 — Add anomaly schemas
- **Objective:** Define validated request/response models for detection submission and signal reads.
- **Covers:** FR-AP-18, FR-AP-20, FR-AP-21, FR-AP-22, FR-AP-23; AC-11–AC-13.
- **Scope:** Literal enums for use case/severity/classification; month validator for `YYYY-MM`; submission request/response; signal item with all D-03 fields and evidence/suppressed; paginated page with `items`, `limit`, `offset`, `has_more`.
- **Files:** `src/app/modules/sourcing/schemas/anomaly.py`.
- **Depends on:** 1.1.
- **Done when:** Models reject invalid enums/months/keys at validation boundary and serialize UUID/date/Decimal/timestamp consistently.
- **Validation:** API tests in Task 4.4; type check.

### Task 4.2 — Implement anomaly read store
- **Objective:** Serve filtered, deterministically ordered bounded signal pages.
- **Covers:** FR-AP-21, FR-AP-22, FR-AP-23; AC-12, AC-13.
- **Scope:** Query `sourcing.anomaly_signals` with optional filters (`use_case`, `supplier_id`, `severity`, `classification`, inclusive `period_from`/`period_to`), order by period DESC/use case/entity type/entity ID/method/signal ID, `limit+1` page semantics via `PageParams`/`split_page`; validate month-start bounds and order; no writes.
- **Files:** `src/app/modules/sourcing/anomaly_runtime/read_store.py`.
- **Depends on:** 1.3, 4.1.
- **Done when:** Store returns bounded pages with accurate `has_more` and all fields.
- **Validation:** API tests in Task 4.4.

### Task 4.3 — Add anomaly routes and register router
- **Objective:** Expose detection submission and signal listing under `/api/v1/sourcing`.
- **Covers:** FR-AP-18–24; AC-11–AC-13.
- **Scope:** `build_anomaly_router`: `POST /anomaly-detections` (`sourcing.report`, correlation ID from request, `201`/`200`, Location header, sanitized `422`); `GET /anomaly-signals` (`sourcing.read`, `page_params`, filters, sanitized `422`); include in `router.py`; no total count; errors sanitized.
- **Files:** `src/app/modules/sourcing/api/anomaly_routes.py`, `src/app/modules/sourcing/router.py`.
- **Depends on:** 3.5, 4.1, 4.2.
- **Done when:** Both routes are registered, permission-enforced, and return contract fields/statuses.
- **Validation:** API tests in Task 4.4.

### Task 4.4 — Test API contracts
- **Objective:** Prove permissions, submission semantics, pagination, filters, ordering, and error handling.
- **Covers:** FR-AP-18–24; AC-11–AC-13.
- **Scope:** PostgreSQL-gated route tests using existing Sourcing API support helpers: unauthenticated/insufficient permission denials, submission `201`/`200`/foreign-key `422`, response fields/correlation, inline-execution absence, pagination bounds/`has_more`, each filter, all-classifications default, combined filters, deterministic ordering, invalid enum/date/range/limit/offset `422`, empty page, no secrets in errors.
- **Files:** `tests/test_sourcing_api_anomaly.py`.
- **Depends on:** 4.3.
- **Done when:** All API tests pass or PostgreSQL-gated skips are reported.
- **Validation:** `uv run pytest tests/test_sourcing_api_anomaly.py`.

---

## Phase 5 — Verification and Scope Check

### Task 5.1 — Run static quality gates
- **Objective:** Verify format, lint, and strict typing.
- **Covers:** AC-14.
- **Scope:** `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`; no new suppressions.
- **Depends on:** 3.4, 3.6, 4.4.
- **Done when:** All static commands pass.
- **Validation:** Recorded command output.

### Task 5.2 — Run focused and full test suites
- **Objective:** Confirm new contracts and prior suites pass.
- **Covers:** AC-14.
- **Scope:** Run all `tests/test_sourcing_anomaly_*.py` and `tests/test_sourcing_api_anomaly.py`, then full `uv run pytest`; record PostgreSQL-gated environment and skips.
- **Depends on:** 5.1.
- **Done when:** All tests pass or skips/failures are explicitly documented.
- **Validation:** Recorded results.

### Task 5.3 — Verify scope and regression boundaries
- **Objective:** Prove the diff matches the approved plan and touches no out-of-scope behavior.
- **Covers:** AC-14; spec constraints.
- **Scope:** Review `git status`/`git diff --stat`: only migration `0009`, new anomaly runtime/schema/routes, additive wiring, new tests, migration inventory updates, and verification record; no changes to `002` modules/catalog, KPI/SLA/analytics/report/ingestion logic, permissions, platform job contracts, dependencies, or unrelated objects.
- **Depends on:** 5.2.
- **Done when:** Diff matches plan §1.1; no secrets or unrelated changes.
- **Validation:** `git status` and `git diff --stat` review.

### Task 5.4 — Write verification evidence record
- **Objective:** Capture reproducible evidence and residual risks.
- **Covers:** AC-14; DoD items 3–5.
- **Scope:** Commands/results, skips (PostgreSQL gates, `002` dependency), AC-to-test mapping, limitations (no scheduler/suppression workflow/ML; replay nuance), rollback note.
- **Files:** `reports/docs/phases/m4/verification/003_anomaly_persistence_verification.md`.
- **Depends on:** 5.3.
- **Done when:** Record is complete, accurate, and links the approved spec/plan.
- **Validation:** Review against spec §8 and plan §1.9.

---

## Acceptance Traceability

| Spec criterion | Tasks |
|---|---|
| AC-01 table columns/checks/pairing/uniqueness | 1.1, 1.2, 1.3 |
| AC-02 `suppressed` reserved/default false/exposed | 1.1, 1.2, 3.1, 3.2, 4.1, 4.2 |
| AC-03 view explicit columns and BI view-only grants | 1.1, 1.2 |
| AC-04 migration reversible/no existing object change | 1.1, 1.2 |
| AC-05 worker handler registered/no inline execution | 3.3, 3.4, 3.5, 3.6, 4.3, 4.4 |
| AC-06 one month, three use cases, all classifications via `002` | 2.1, 2.2, 3.3, 3.4 |
| AC-07 M3 eligibility extraction | 2.1, 2.2 |
| AC-08 evidence lineage/no secrets | 2.1, 2.2, 3.1, 3.3, 3.4, 4.4 |
| AC-09 transactional snapshot replacement/signal_id/stale delete/rollback | 3.1, 3.2 |
| AC-10 same-job replay and concurrent same-month safety | 3.1, 3.2, 3.3, 3.4 |
| AC-11 submission route permission/status/fields | 3.5, 3.6, 4.1, 4.3, 4.4 |
| AC-12 read route permission/pagination/filters/order/fields | 4.1, 4.2, 4.3, 4.4 |
| AC-13 sanitized 422s and empty page | 4.1, 4.2, 4.3, 4.4 |
| AC-14 no regressions and quality gates | 5.1, 5.2, 5.3, 5.4 |

## Plan Approval

**Feature tasks:** Approved — 2026-12-15 by the project owner.  
**Implementation authorization:** Granted 2026-12-17; implemented in M4 Stage 3 on 2026-12-17 (see `execution_plan.md` Stage 3 gate).
