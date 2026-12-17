# 003 — Anomaly Persistence, Detection Job, and Signal API: Plan

**Status:** Approved — feature plan approved by the project owner 2026-12-15; implemented for M4 Stage 3 on 2026-12-17  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-15) · [`tasks.md`](tasks.md)  
**Phase stage:** Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D03 (approved — Batch 1); M4-D02/D-02.1 and SDD `002` (engine contract)  
**Governing requirements:** PRD FR-EXC-02, Roadmap M4 signal monitoring; ADR-002, ADR-010; INV-003, INV-006, INV-008, INV-009, INV-012, INV-014, INV-016, INV-017

---

## 1. Implementation Approach

### 1.1 Change map

| Area | Artifact | Change |
|---|---|---|
| Migration | `database/migrations/versions/0009_sourcing_anomaly_signals.py` (new) | `sourcing.anomaly_signals` table, constraints/indexes, `analytics_sourcing.v_anomaly_signals`, BI grants, reversible |
| Table metadata | `src/app/modules/sourcing/anomaly_runtime/tables.py` (new) | Core `Table` object for `anomaly_signals`; no `create_all()` |
| Extraction | `src/app/modules/sourcing/anomaly_runtime/extraction.py` (new) | Read curated snapshot via `analytics.inputs.read_curated_inputs`; map eligible rows to `002` observation types per §1.3 |
| Store | `src/app/modules/sourcing/anomaly_runtime/store.py` (new) | Advisory-locked transactional month snapshot replacement, natural-key upsert preserving `signal_id`, stale deletion, replay summary read |
| Worker handler | `src/app/modules/sourcing/anomaly_runtime/handler.py` (new) | `sourcing.anomaly_detection` handler: validate payload, load catalog, extract, invoke `002` engine for three use cases, persist, map failures |
| Submission | `src/app/modules/sourcing/anomaly_runtime/submission.py` (new) | `sourcing.anomaly_detection` idempotent job submission, namespaced idempotency key, one month per job |
| Read store | `src/app/modules/sourcing/anomaly_runtime/read_store.py` (new) | Filtered bounded reads ordered by period DESC, use case, entity type, entity ID, method, signal ID |
| Package export | `src/app/modules/sourcing/anomaly_runtime/__init__.py` (new) | Public runtime exports only |
| Schemas | `src/app/modules/sourcing/schemas/anomaly.py` (new) | Request/response models with Literal enums, max lengths, month validation |
| Routes | `src/app/modules/sourcing/api/anomaly_routes.py` (new) | `POST /anomaly-detections`, `GET /anomaly-signals` |
| Wiring | `src/app/modules/sourcing/services.py`, `router.py`, `module.py` | Add read store + submission service; include router; register worker handler |
| Tests | `tests/test_sourcing_anomaly_migration.py`, `tests/test_sourcing_anomaly_extraction.py`, `tests/test_sourcing_anomaly_store.py`, `tests/test_sourcing_anomaly_handler.py`, `tests/test_sourcing_anomaly_submission.py`, `tests/test_sourcing_api_anomaly.py` (new); update `tests/test_sourcing_analytics_migration.py` inventory/head | Schema/view/grants, extraction, store/idempotency/concurrency, handler/API contracts |
| Evidence | `reports/docs/phases/m4/verification/003_anomaly_persistence_verification.md` (new) | Commands, results, skips, residual risks |

**No changes to** existing tables/views, KPI/SLA/analytics/report/ingestion behavior, curation, permissions, platform job contracts, threshold catalog, or `002` pure modules.

### 1.2 Component responsibilities

| Component | Responsibility | Must not do |
|---|---|---|
| Migration | Authoritative DDL, checks, uniqueness, view explicit columns, BI grants | Add run/workflow/ML columns; alter existing objects |
| Extraction | Map curated snapshot rows into `002` observations using existing M3 eligibility semantics | Duplicate measures, thresholds, baselines, or classification; fabricate values |
| Store | One transaction per month snapshot with advisory lock, upsert, stale delete, `detected_at` write | Classify, read curated data, mutate prior snapshot on failure |
| Handler | Job payload validation, catalog load, engine invocation, row/evidence assembly, error mapping | Inline API execution; own classification logic |
| Submission | Validate month/key, namespace idempotency key, create `QUEUED` job | Execute detection inline |
| Read store/routes | Permission-enforced filtered bounded reads and submissions | Write detection state except job creation |

### 1.3 Extraction contract (consumed by `002`)

Extraction reads one curated snapshot with `read_curated_inputs(engine)` and emits `002` observation records for the trailing 12-month baseline window plus detection month. Reuse `kpi.facts.is_eligible`, `quote_response_days`, and enum statuses; do not re-implement formulas.

| Use case | Eligible curated rows | Observation mapping | Category |
|---|---|---|---|
| `price_deviation` | POs not `CANCELLED`, supplier and `ordered_on` present, PO validation eligible, PO currency valid, `total_amount` present, PO reconciliation `CONFIRMED` with existing requisition, and **exactly one** linked quote matched by `(requisition_id, supplier_id, currency)` with `amount` present, quote reconciliation `CONFIRMED`, quote validation eligible | `entity_id=po.id`, `supplier_id=po.supplier_id`, `ordered_on=po.ordered_on`, PO amount, quote amount, currency | Supplier `category` from curated suppliers |
| `lead_time` | Deliveries with `delivered_on` present, linked existing PO, delivery reconciliation `CONFIRMED`, delivery validation eligible, PO `committed_delivery_date` and `ordered_on` present satisfying existing OTD eligibility (`delivered_on >= ordered_on`) | `entity_id=delivery.id`, `supplier_id=po.supplier_id`, committed date, delivered date; event date = `delivered_on` | Supplier `category` |
| `response_time` | Quotes with supplier present, `quoted_on` present, `requisition_id` present with quote reconciliation `CONFIRMED`, existing requisition, quote validation eligible, response days computable (`quoted_on >= requested_on`) | `entity_id=quote.id`, `supplier_id=quote.supplier_id`, requested date, quoted date; event date = `quoted_on` | Supplier `category` |

- Observation `category` is `None` when the supplier is not found or category is missing; never inferred.
- Extraction also returns `origin_source_id` by `(entity_type, entity_id)` from `DocumentNumbers` for evidence lineage; rows without a resolvable origin source are treated as ineligible (fail closed, no fabricated provenance).
- Entity/supplier IDs convert curated UUID strings to `uuid.UUID` at the persistence boundary.
- `002` still enforces metric-level inputs; extraction excludes rows that are unlinked, ineligible, ambiguous, or lack required inputs before the engine call.

### 1.4 Persistence, snapshot replacement, and idempotency

- Schema: D-03 columns only in `sourcing.anomaly_signals`; checks for enums, use-case/entity pairing, first-day `detection_period`, non-blank method/version; unique `(use_case, entity_type, entity_id, detection_period, detection_method)`; `signal_id` default `gen_random_uuid()`; `detected_at` default `now()`; `suppressed` default `false`; evidence JSONB non-null.
- Indexes support API filters and ordering: `(detection_period DESC, use_case, entity_type, entity_id, detection_method, signal_id)`, `(supplier_id, detection_period)`, `(severity, classification)`.
- View: `analytics_sourcing.v_anomaly_signals` selects the explicit column list from `sourcing.anomaly_signals`; migration revokes `bopf_bi_reader` table/schema access and grants `SELECT` on the view only (plus `USAGE` on `analytics_sourcing` already held).
- Replacement algorithm inside one `engine.begin()` transaction:
  1. Acquire transaction-scoped advisory lock keyed to `(detection_period, detection_method)` to serialize same-month writers; different months/methods do not block each other.
  2. Upsert each result row with `INSERT ... ON CONFLICT (use_case, entity_type, entity_id, detection_period, detection_method) DO UPDATE` updating classification, severity, baseline fields, `detection_version`, `evidence`, `detected_at`; `signal_id` and `suppressed` are not overwritten.
  3. Delete rows for `(detection_period, detection_method)` whose natural keys are absent from the new result set; zero results delete all deterministic rows for that month.
  4. Commit once. Any exception rolls back all rows, leaving the prior snapshot intact.
- Multiple detection methods coexist; replacement only touches the handler's method (`deterministic`).
- Evidence adds `job_id`, `correlation_id`, `origin_source_id`, and the observed metric to the engine's baseline evidence; no raw config file, path, or secret.
- Replay handling without a run table: before evaluating, the handler asks the store for a prior summary of rows for `(period, method)` whose `evidence->>'job_id'` equals the current job ID. If found, it returns that recorded summary without rewriting. If the prior successful run produced zero rows, recomputation is naturally effect-idempotent (same zero result, stale delete no-op). Platform job lifecycle prevents a `SUCCEEDED` job from being claimed again.
- Worker failure mapping: malformed payload/invalid period/unsupported use case → `PermanentJobError("ANOMALY_JOB_INVALID")`; catalog failure → `PermanentJobError("ANOMALY_CONFIG_INVALID")`; contract errors → `PermanentJobError("ANOMALY_CONTRACT_INVALID")`; SQLAlchemy failure → `TransientJobError("ANOMALY_DATABASE_ERROR")` (transaction rolled back); unexpected → `PermanentJobError("ANOMALY_INTERNAL_ERROR")`. Logs carry job/correlation/period/counts/outcome only.
- No job/run/correlation columns outside evidence (resolved clarification).

### 1.5 Submission API contract

- `POST /api/v1/sourcing/anomaly-detections` via `build_anomaly_router`; `require_permission(SourcingPermission.REPORT.value)` (`sourcing.report`) with `AuthenticatedIdentity` (mirrors `/analytics/refresh`).
- Request: `idempotency_key` (1–255, non-blank), `detection_period` (`YYYY-MM` validated to first day; reject invalid month/year). Response: `job_id`, `job_status`, `created`, `detection_period`, `correlation_id`; `Location: /api/v1/sourcing/anomaly-signals?period_from=...&period_to=...`; `201` new, `200` replay; `422` with sanitized `{"code": "invalid_anomaly_submission", ...}` for invalid input or key belonging to another job type.
- Submission stores payload `{"submitted_by", "detection_period": "YYYY-MM-01", "_submission_nonce"}`; namespaced key format mirrors `AnalyticsRefreshSubmissionService` (`sourcing.anomaly_detection:<sha256(actor + NUL + key)>`).
- `POST` never runs detection inline.

### 1.6 Read API contract

- `GET /api/v1/sourcing/anomaly-signals`; `sourcing.read`.
- Use `page_params`/`split_page` (`limit` 1–200 default 50, `offset` ≥ 0, `has_more`); no total count (entity-list pattern).
- Filters: `use_case`, `supplier_id`, `severity`, `classification`, `period_from`, `period_to`. Period boundaries must be first-day month dates; `period_to >= period_from`; invalid values → `422` sanitized code `invalid_anomaly_query`.
- No `classification` filter means all classifications; no filters means all stored signals.
- Ordering: `detection_period DESC, use_case, entity_type, entity_id, detection_method, signal_id`.
- Item exposes all §4.1 fields (UUIDs/decimals/dates/timestamps serialized per existing schema conventions) including `evidence` and `suppressed`.

### 1.7 Security, observability, and boundaries

- Permissions declared by Sourcing; no new permissions or roles. BI reader uses the view only; API uses tables through the application role.
- No raw payloads, secrets, config paths, or stack traces in responses/errors. Structured logs carry job/correlation/period/counts/outcome.
- Signals are human-review inputs only; no external side effects, notifications, workflow state, or automatic business actions.
- Configuration: reuse `config/anomaly_thresholds.yaml` via `002` loader; no new settings or dependency.

### 1.8 Test strategy

| Test file | Coverage |
|---|---|
| `tests/test_sourcing_anomaly_migration.py` (PostgreSQL-gated) | Table columns/types/checks/natural-key uniqueness/use-case pairing; view explicit columns; `bopf_bi_reader` view-only grants; downgrade/upgrade reversibility; no changes to prior objects |
| `tests/test_sourcing_anomaly_extraction.py` | Eligibility per use case (cancelled/unlinked/ambiguous/thin/missing inputs excluded); category/origin mapping; observation fields match `002` types; no formula duplication |
| `tests/test_sourcing_anomaly_store.py` (PostgreSQL-gated where needed) | Transactional replacement, `signal_id` preservation, stale deletion, zero-result deletion, method coexistence, rollback on failure, advisory-lock serialization, replay summary |
| `tests/test_sourcing_anomaly_handler.py` | Payload validation, engine invocation for three use cases, all classifications persisted, evidence lineage, error mapping (permanent/transient), replay no-rewrite |
| `tests/test_sourcing_anomaly_submission.py` | Namespacing, month validation, `201`/`200` replay, foreign job-type key rejection, `QUEUED` job creation |
| `tests/test_sourcing_api_anomaly.py` (PostgreSQL-gated) | Permissions (`sourcing.report`/`sourcing.read`), submission statuses/fields, pagination bounds, all filters, all-classifications default, ordering, `422` cases, empty page; route registration |

### 1.9 Verification, rollback, and handoff

- Gates: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, focused anomaly tests, then full `uv run pytest`; PostgreSQL-gated tests require `BOPF_TEST_DATABASE_URL` and their skips must be reported.
- Record results in `reports/docs/phases/m4/verification/003_anomaly_persistence_verification.md`.
- **Rollback:** downgrade `0009` removes view, grants, and table; delete new runtime/schema/route/test files and wiring changes. No existing data is modified by the migration.
- **Handoff:** M5 consumes business-level fields via table/view; `004` adds a different `detection_method` without schema changes.

---

## 2. Resolved Plan Questions

| Question | Decision |
|---|---|
| Runtime package placement | New `anomaly_runtime` package keeps `002` pure `anomaly` package free of persistence/clock/network imports |
| Extraction source | Existing `read_curated_inputs` snapshot plus `kpi.facts` eligibility helpers; no duplicate SQL eligibility logic |
| Idempotency without extra lineage table | Natural-key upsert preserving `signal_id`; replay detected from existing month/method rows tagged with the job ID in evidence; transaction rollback for partial writes |
| Concurrent same-month jobs | Transaction-scoped advisory lock keyed to month + method; complete snapshots only |
| API shape | Follows existing Sourcing list/refresh patterns (`pagination.py`, analytics routes); `has_more` page without total |
| BI contract | Explicit-column view in `analytics_sourcing`; `bopf_bi_reader` view-only SELECT; table remains authoritative |
| Existing tests | Update analytics migration inventory/head expectations to include `0009` and `v_anomaly_signals`; no behavioral changes |

---

## 3. Implementation Constraints

1. No changes to `002` pure modules or threshold catalog; handler consumes `002` engine/loader only.
2. No ML methods, MLflow/DVC, exception workflow fields, suppression writes, scheduler, n8n, reports, or UI.
3. No new dependency, permission, role, setting, or infrastructure.
4. Decimal values persisted as `Numeric`; no float arithmetic; classification remains in `002`.
5. No startup DDL; migration `0009` is the only schema authority; hand-written and reversible.
6. No raw config/secrets/business payloads in errors or logs; evidence contains only documented traceability/baseline keys.
7. No inline execution in API routes; submission always creates a persistent `QUEUED` job.

---

## 4. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Extraction eligibility drifts from M3 KPI semantics | Reuse `read_curated_inputs`, `kpi.facts`, and status enums; test ineligible/excluded cases explicitly |
| Concurrent same-month jobs leave mixed rows | Advisory xact lock on month+method; single transaction for upsert + stale delete; concurrency test |
| Replay overwrites `detected_at` or duplicates rows | Deterministic upsert on natural key preserving `signal_id`; replay summary check; `detected_at` only set on actual write |
| Schema drifts from D-03/M5 contract | Migration test asserts exact columns/types/checks; view explicit columns; no extra columns |
| Migration breaks existing analytics migration tests | Update inventory/head expectations and verify full migration round trip |
| BI role gains unintended access | Revoke table/schema access; grant only view SELECT; grant test asserts table access denied |
| Decimal/UUID conversion errors | Convert at persistence boundary with explicit typing; contract tests cover all field mappings |

---

## 5. Approval

**Feature spec:** Approved — 2026-12-15 by the project owner.  
**Feature plan:** Approved — 2026-12-15 by the project owner.  
**Feature tasks:** Approved — 2026-12-15 by the project owner; see [`tasks.md`](tasks.md).  
**Implementation authorization:** Granted 2026-12-17; implemented in M4 Stage 3 on 2026-12-17 (see `execution_plan.md` Stage 3 gate).
