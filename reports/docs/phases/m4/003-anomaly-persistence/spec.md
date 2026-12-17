# 003 — Anomaly Persistence, Detection Job, and Signal API

**Phase:** M4 — Predictive Analytics & Anomaly Detection  
**Status:** Approved — feature specification approved by the project owner 2026-12-15; implemented for M4 Stage 3 on 2026-12-17  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Governing decisions:** D-03 (approved — Batch 1); D-02/D-02.1 and SDD `002` (classification engine); D-01/SDD `001` (synthetic provenance where used)  
**Governing requirements:** PRD FR-EXC-02, Roadmap §3 M4 ("signals integrated into operational monitoring"); INV-003, INV-006, INV-008, INV-009, INV-012, INV-014, INV-016, INV-017; ADR-002, ADR-010  
**Execution stage:** Stage 1 per implementation plan §7  
**Decision status affecting this spec:** D-03 and D-02 are approved. This feature persists determined signals; it does not approve ML.

---

## 1. Purpose, context, and expected outcome

M4's deterministic engine (`002`) classifies eligible sourcing events in memory. M4 needs those results stored authoritatively, produced asynchronously, exposed for operational monitoring through the existing API pattern, and readable by BI through a contract view, while keeping the schema stable for M5 narrative consumption and future detection methods.

**Expected outcome:** `sourcing.anomaly_signals` persists one complete result set per detection month, a registered worker job evaluates a chosen month for all three use cases, a Sourcing endpoint submits those jobs idempotently, `GET /api/v1/sourcing/anomaly-signals` serves paginated filtered reads, and `analytics_sourcing.v_anomaly_signals` exposes a read-only BI contract.

**Requirements addressed:** PRD FR-EXC-02; M4-D03; M4 exit criteria 5–7; INV-008, INV-009, INV-012, INV-014.

---

## 2. Scope

### Included

- Migration `0009_sourcing_anomaly_signals`: `sourcing.anomaly_signals` table, constraints/indexes, and `analytics_sourcing.v_anomaly_signals` view with `bopf_bi_reader` SELECT grant.
- Worker job `sourcing.anomaly_detection` that extracts curated inputs, invokes the `002` engine for all three use cases for one calendar month, and transactionally replaces that month's deterministic snapshot.
- Sourcing submission endpoint `POST /api/v1/sourcing/anomaly-detections`.
- Sourcing read endpoint `GET /api/v1/sourcing/anomaly-signals`.
- Tests for schema/view, extraction, job idempotency/failure, API permissions/pagination/filters, and M5 schema stability.

### Excluded

- Classification thresholds, measures, baseline, severity, or fallback logic — owned by `002` and consumed, never re-implemented.
- ML models, MLflow, DVC, or ML detection methods — owned by `004`/`005` and gated by D-04/D-05/D-06.
- Background scheduler, automatic post-ingestion triggers, n8n notifications, report generation, or UI.
- Manual suppression workflow (`suppressed` is a reserved field only).
- Exception-workflow columns or behavior: no status, assignee, resolution, notes, or workflow transitions (M6 scope; INV-012).
- Changes to KPI, SLA, analytics refresh, reports, curated identity, validation, ingestion, or platform job contracts.

---

## 3. Functional requirements

### Schema, view, and stability contract

- **FR-AP-01** — The feature shall create `sourcing.anomaly_signals` with exactly the D-03 columns and value sets defined in §4; no ML-internal or exception-workflow columns shall be added.
- **FR-AP-02** — The table shall constrain use-case/entity-type pairings: `price_deviation → purchase_order`, `lead_time → delivery`, and `response_time → quote`.
- **FR-AP-03** — The table shall enforce uniqueness of `(use_case, entity_type, entity_id, detection_period, detection_method)`, allowing distinct detection methods to coexist for the same event and period.
- **FR-AP-04** — `suppressed` shall default to `false`, be non-null, be exposed in reads, and remain `false` for all rows written by this feature; no suppression write operation is provided.
- **FR-AP-05** — The feature shall create `analytics_sourcing.v_anomaly_signals` with an explicit column list matching §4, revoke table and `PUBLIC` access from `bopf_bi_reader`, and grant only `SELECT` on the view.
- **FR-AP-06** — The view and API are derived read surfaces; `sourcing.anomaly_signals` remains the authoritative store (INV-006). Later column changes shall not silently alter the view's exposed contract.
- **FR-AP-07** — The migration shall be hand-written, versioned, and reversible without startup DDL; no existing table or view definition changes.

### Detection job and engine integration

- **FR-AP-08** — The detection job shall run as registered worker handler `sourcing.anomaly_detection` outside API requests (INV-008); no detection executes inline in an API handler.
- **FR-AP-09** — A job shall evaluate exactly one supplied calendar-month detection period for all three use cases by invoking the `002` classification engine with the validated threshold catalog; it shall not duplicate classification logic.
- **FR-AP-10** — The job shall extract eligible curated observations for the detection month and its trailing 12-month baseline window using existing M3 KPI eligibility semantics (confirmed links, validation/reconciliation status, present inputs), and shall omit ineligible records rather than fabricate values.
- **FR-AP-11** — The job shall persist every result returned by the engine — `ANOMALY`, `NORMAL`, and `INSUFFICIENT_DATA` — including severity, baseline fields, detection method/version, and evidence.
- **FR-AP-12** — Evidence JSONB shall include run/source lineage (`job_id`, `correlation_id`, `origin_source_id`) and the engine's baseline evidence (window, sample counts, multiplier, baseline statistics, observed metric, and standardized deviation where computable), with no secrets or raw configuration values.
- **FR-AP-13** — For a detection month, the job shall atomically replace that month's deterministic snapshot: upsert rows by the natural key in FR-AP-03 while preserving existing `signal_id`, and delete stale deterministic rows for that month absent from the new result. Any failure shall leave the previous snapshot unchanged, with no partial write.
- **FR-AP-14** — Re-delivery of the same job shall not duplicate effects; if the job already succeeded, the handler shall return its recorded success summary. A new job for the same month shall replace the prior deterministic snapshot.
- **FR-AP-15** — Concurrent detection jobs for the same month shall not interleave into a mixed snapshot; the final state shall reflect one complete run.
- **FR-AP-16** — `detected_at` shall be recorded by persistence at write time; classification inputs shall not use wall-clock time. The job shall carry and persist its correlation ID (INV-014).
- **FR-AP-17** — Invalid threshold configuration, malformed job payload, or invalid detection period shall fail permanently with a sanitized error code; transient database failures shall be retryable and roll back cleanly.

### Job submission API

- **FR-AP-18** — `POST /api/v1/sourcing/anomaly-detections` shall require `sourcing.report` and accept `idempotency_key` (1–255 characters) and `detection_period` (`YYYY-MM`).
- **FR-AP-19** — Submission shall persist a `QUEUED` job and return without executing detection inline. A new job returns `201`; replay with the same submitter-namespaced idempotency key returns the existing job with `200` and `created=false`. A key belonging to another job type is rejected with `422`.
- **FR-AP-20** — Submission responses shall include `job_id`, `job_status`, `created`, `detection_period`, and `correlation_id`; invalid periods or keys shall return `422` with a sanitized error.

### Read API

- **FR-AP-21** — `GET /api/v1/sourcing/anomaly-signals` shall require `sourcing.read` and return bounded pagination following the existing entity route pattern: `limit` default 50 (max 200), `offset` ≥ 0, `items`, `limit`, `offset`, `has_more`.
- **FR-AP-22** — The read endpoint shall support optional filters by `use_case`, `supplier_id`, `severity`, `classification`, and inclusive detection-period range (`period_from`, `period_to`, month-start dates), and shall return all classifications when no classification filter is supplied.
- **FR-AP-23** — Results shall be deterministically ordered by detection period newest first, then use case, entity type, entity ID, detection method, and signal ID; each item shall expose the §4 fields including evidence and `suppressed`. Invalid filter values shall return `422`.
- **FR-AP-24** — Read and submission responses shall contain no secrets, credentials, internal stack traces, or ML-internal fields; logs shall record job/correlation identifiers, period, counts, and outcome without raw business payloads.

---

## 4. Signal schema and stability contract

### 4.1 `sourcing.anomaly_signals`

| Column | Contract |
|---|---|
| `signal_id` | UUID primary key, generated on insert; preserved by natural-key upsert |
| `use_case` | `price_deviation`, `lead_time`, `response_time` |
| `entity_type` | `purchase_order`, `quote`, `delivery`; paired with `use_case` per FR-AP-02 |
| `entity_id` | UUID reference to the authoritative curated entity |
| `supplier_id` | Non-null UUID reference to the supplier |
| `detection_period` | Date constrained to the first day of a calendar month |
| `detected_at` | Timezone-aware timestamp set at persistence |
| `classification` | `ANOMALY`, `NORMAL`, `INSUFFICIENT_DATA` |
| `severity` | `HIGH`, `MEDIUM`, `LOW`, `NONE` |
| `deviation_value` | Nullable decimal; signed observed minus baseline mean in metric units |
| `baseline_value` | Nullable decimal; baseline mean when resolved |
| `baseline_basis` | Nullable; `supplier`, `category`, or `global` |
| `detection_method` | Non-empty identifier, e.g. `deterministic` |
| `detection_version` | Non-empty version identifying the applied rules/configuration |
| `evidence` | Non-null JSON object with the required lineage/baseline keys in FR-AP-12 |
| `suppressed` | Boolean, not-null, default `false` |

Nullable baseline fields follow the engine: absent when no baseline resolved; zero-SD abstention may retain a resolved baseline and evidence.

### 4.2 M5 stability contract

- Downstream consumers rely on the §4.1 business fields and enum values; `signal_id` identifies a signal across re-evaluations of the same natural key.
- `detection_method` and `detection_version` identify the producer and are not part of M5's business query semantics.
- `evidence` is supporting context with required traceability keys; consumers must not depend on undocumented extra keys.
- `analytics_sourcing.v_anomaly_signals` exposes the same columns explicitly and is read-only. Future methods (such as ML) add rows with a different `detection_method`, not new ML-specific columns or a schema migration for M5.

---

## 5. Edge cases and error behavior

- No eligible records for a month → job succeeds with zero signals; any prior deterministic rows for that month are removed as stale.
- Thin supplier/category or missing category → persisted `INSUFFICIENT_DATA` result from the engine with severity `NONE` and no fabricated baseline.
- Replay of a succeeded job → no duplicate rows or snapshot change.
- Two new jobs for the same month → complete snapshots only; no mixed or partially replaced month.
- Job fails after extraction or during write → transaction rolls back; previous month snapshot remains intact.
- Malformed period (e.g. `2026-13`, missing month, non-month date) → `422` on submission; invalid job payload → permanent job failure.
- Idempotency key reused for a different job type → `422`, existing job unchanged.
- Unsupported filter enum/date or limit/offset out of range → `422`; valid query with no matches → empty page.
- Direct BI role access to `sourcing.anomaly_signals` or other `analytics_sourcing` tables → denied; only granted views are readable.
- Invalid threshold catalog at job execution → permanent failure with sanitized code; no rows written.

---

## 6. Non-functional requirements and constraints

- **Authority:** Sourcing owns the schema, job, routes, and rules; no Platform Core business logic (INV-003).
- **Determinism and idempotency:** classification comes from `002`; persistence is replay-safe and transactionally consistent (INV-009, INV-010).
- **Traceability:** every signal records entities, period, method/version, and job/correlation/source lineage in evidence (INV-014).
- **Safety:** signals surface for human review only and trigger no autonomous actions; no exception-workflow state (INV-012).
- **Security:** route permissions enforced; errors sanitized; configuration and credentials never exposed (INV-016).
- **Compatibility:** no changes to existing APIs, jobs, schemas, KPI/SLA/analytics/report contracts, or dependencies; no new infrastructure (INV-017).
- **Verification:** migration and view tests require PostgreSQL where applicable; API/job contract tests run under the existing test patterns.

---

## 7. Acceptance criteria

- [ ] **AC-01** — `sourcing.anomaly_signals` exists with the exact §4.1 columns, enum checks, use-case/entity pairing, and natural-key uniqueness.
- [ ] **AC-02** — `suppressed` is always `false` in this feature, exposed in reads, with no suppression write path.
- [ ] **AC-03** — `analytics_sourcing.v_anomaly_signals` exposes explicit columns; `bopf_bi_reader` has read-only view access and no table access.
- [ ] **AC-04** — Migration is reversible and changes no existing schema object.
- [ ] **AC-05** — `sourcing.anomaly_detection` is a registered worker handler; submission never executes detection inline.
- [ ] **AC-06** — A job evaluates one month for all three use cases via `002` and persists `ANOMALY`, `NORMAL`, and `INSUFFICIENT_DATA` results.
- [ ] **AC-07** — Extraction applies existing M3 eligibility semantics and omits ineligible records.
- [ ] **AC-08** — Evidence contains job/correlation/source lineage and required baseline evidence; no secrets.
- [ ] **AC-09** — Re-running a month atomically replaces its deterministic snapshot, preserves `signal_id` for unchanged natural keys, removes stale rows, and rolls back cleanly on failure.
- [ ] **AC-10** — Same-job retry is idempotent; concurrent same-month jobs never leave a mixed snapshot.
- [ ] **AC-11** — `POST /api/v1/sourcing/anomaly-detections` enforces `sourcing.report`, validates input, and returns `201`/`200` with the submission response fields.
- [ ] **AC-12** — `GET /api/v1/sourcing/anomaly-signals` enforces `sourcing.read`, bounded pagination, all five filters, all-classifications default, deterministic ordering, and complete signal fields.
- [ ] **AC-13** — Invalid filters, periods, and keys return sanitized `422` responses; no-match queries return an empty page.
- [ ] **AC-14** — No KPI, SLA, analytics, report, ingestion, curated, or platform job contract regresses; relevant lint, format, type, and test gates pass.

---

## 8. Definition of Done, dependencies, and approval

### Definition of Done

1. This specification is approved by the project owner.
2. Plan and tasks are approved and explicit implementation authorization is issued.
3. Every acceptance criterion has observable test or execution evidence, including PostgreSQL-gated schema/worker tests where required.
4. No prior-phase test regresses; quality gates pass.
5. Limitations, skips, and residual risks are reported.

### Dependencies

- **Requires:** D-03 approved; SDD `002` engine and threshold catalog (implementation of `003` depends on `002` code being available); existing platform job dispatcher/store, curated/analytics inputs, auth, and migration infrastructure.
- **Consumed by:** M5 narrative generation (business-level signals), `004-ml-evaluation` (labeled evaluation and future method coexistence), BI via `analytics_sourcing.v_anomaly_signals`.

### Resolved clarifications (approved 2026-12-15)

| Point | Decision |
|---|---|
| Job trigger | Sourcing `POST /anomaly-detections` endpoint requiring `sourcing.report`, one detection month per job (additive to D-03's read route) |
| Re-run behavior | Transactional snapshot replacement per month and detection method |
| Suppression | Reserved column only, always `false`, no write endpoint |
| API scope | All classifications stored and returned by default; optional classification filter |
| Lineage | Exact D-03 column list; job/correlation/source lineage stored in `evidence` JSONB |

### Approval

**Feature spec:** Approved — 2026-12-15 by the project owner.  
**Feature plan and tasks:** Approved — 2026-12-15 by the project owner.  
**Implementation authorization:** Granted 2026-12-17; implemented in M4 Stage 3 on 2026-12-17 (see `execution_plan.md` Stage 3 gate).
