# M4 — Predictive Analytics & Anomaly Detection Execution Plan

**Project:** Business Operations Platform Foundation (BOPF)  
**Phase:** M4 — Predictive Analytics & Anomaly Detection  
**Status:** Approved — M4 Execution Plan approved by the project owner 2026-12-15; Stages 0–7 passed; M4 signed off 2026-12-18
**Previous phase:** M3 — Business Intelligence (signed off 2026-12-12)  
**Decision baseline:** M4-D01 through M4-D06 approved (Batch 1–3, 2026-12-14); D-04 outcome recorded 2026-12-17 approving `price_deviation`, `lead_time`, and `response_time`  
**SDD baseline:** Packages `001`–`005` approved (spec, plan, tasks) as of 2026-12-15; `006` is closed and folded into `003`  
**Execution authorization:** Stages 0–7 executed and completed (Stage 0 2026-12-15; Stages 1–2 2026-12-16; Stages 3–5 2026-12-17; Stages 6–7 2026-12-18); project-owner M4 phase sign-off recorded 2026-12-18

---

## 1. Purpose and Execution Discipline

This plan is the controlled execution record for implementing the approved M4 Predictive Analytics & Anomaly Detection phase. It translates the approved M4 decisions (`implementation_plan.md`) and the approved feature SDD packages into a sequential workflow with observable deliverables and hard stage gates.

Its purpose is to answer: **given what has already been decided, exactly how do we implement and verify it without losing control?**

The Execution Plan controls:

- Phase-level implementation sequence and stage gates.
- Conditional activation of `004-ml-evaluation` and `005-ml-reproducibility`.
- Cross-feature dependencies and the D-04 human decision boundary.
- The single integrated acceptance and one-time falsification pass.
- Phase-level evidence, Post-Implementation Review completion, and sign-off.

Each Feature SDD controls feature behavior, internal design, and task order under `reports/docs/phases/m4/<NNN-feature-slug>/`. Neither document replaces the other.

### Execution discipline

1. Execute stages sequentially. No stage begins until its predecessor's gate passes.
2. Implement only the approved feature set (`001`–`005`); `006` is not separate executable work. No speculative capability.
3. Use the smallest implementation that satisfies the approved contract.
4. Do not add dependencies, infrastructure, routes, permissions, or abstractions beyond those approved.
5. Do not silently change an approved decision or feature contract.
6. Verify runtime, database, analytical, and API behavior — not the presence of files.
7. Record reproducible evidence for every stage under `reports/docs/phases/m4/verification/`.
8. A failed gate or qualification stops the affected work until remediation or a reopened decision is approved.
9. Conditional stages may close as **not activated** only with the recorded gate outcome that justifies closure. Absence of a decision is not activation or closure.
10. Implementation begins only after this plan is approved and explicit M4 execution authorization is issued.

The operating protocol is: **Analyze → Challenge → Recommend → Human decision → Plan → Approval → Implement → Validate → Report.**

---

## 2. Execution Preconditions

### 2.1 Required preconditions and stage-entry gates

| Precondition | Required evidence | Current status |
|---|---|---|
| M3 completion | M3 Stage 8 sign-off and closure evidence (`m3/verification/stage_8_verification.md`) | Satisfied (2026-12-12) |
| M4 scope and decisions | Approved decision register M4-D01 through M4-D06 | Approved (Batch 1–3, 2026-12-14); D-04 outcome recorded 2026-12-17 (all three use cases approved) |
| Feature SDDs | Approved packages `001`–`005` (spec, plan, tasks); `006` closed and folded into `003` | Approved (2026-12-14/15); `006` closed (2026-12-15) |
| Execution Plan | This document approved | Approved (2026-12-15) |
| Repository baseline | `main` tracking `origin/main`; clean working tree; expected HEAD at approval time | Satisfied at draft (`0c1987a`); Stage 0 revalidates |
| Tooling | Python 3.11+, `uv`, `uv.lock` integrity, Ruff, Mypy, Pytest, Docker, Compose, Git | Stage 0 verifies |
| Database | PostgreSQL 16 reachable; Alembic head `0008_report_validation_correlation`; no `0009`; no anomaly table or view | Stage 0 verifies |
| Data and ML scaffold | `data/synthetic/` contains only `.gitkeep`; `params.yaml` is comment-only; `dvc.yaml` is an unused scaffold; no `.dvc/`; `mlruns/` is Git-ignored | Stage 0 verifies |
| Cross-feature sequencing | `004` requires `005`'s canonical `params.yaml`; Stage 4 executes `005` Task 1.1 after evaluability is confirmed, before fitting; Stage 5 activates only after a Stage 4 approved result envelope | **Satisfied** — sequencing interpretation executed in Stage 4 and Stage 5 |
| D-04 human decision | Recorded `d04_approval.json` or an explicit do-not-proceed record after the `001` assessment | Satisfied — `owner-decision-2026-12-17-d04` records approval of all three use cases |
| Stage 5 activation | At least one Stage 4 result envelope for a D-04-approved use case | Satisfied — three approved result envelopes produced in Stage 4 |
| Human authorization | Explicit project-owner authorization for M4 execution | Stages 0–5 executed/completed; Stages 6–7 not authorized |

Stage 0 requires M3 completion, the approved decisions and SDDs, this plan, the repository baseline, tooling, database, data/ML scaffold, and explicit execution authorization. The cross-feature sequencing and D-04 rows are Stage 4 entry gates; the Stage 5 activation row is evaluated at the Stage 4 gate and does not block Stage 0.

### 2.2 Pre-implementation sequence

1. Approve this Execution Plan.
2. Obtain explicit M4 execution authorization.
3. Run Stage 0 and record its evidence.

No production functionality is implemented before these three steps complete.

### 2.3 Stage 0 verification targets

Stage 0 must revalidate:

- Branch, HEAD, working-tree cleanliness, and that every commit since the M3 sign-off is documentation-only.
- `uv lock --check`, Ruff format/lint, strict Mypy, and the full baseline Pytest suite; record the actual test count and any skips (M3 recorded 1137 passed at sign-off).
- Docker/Compose availability and PostgreSQL 16 connectivity at revision `0008_report_validation_correlation`.
- Absence of migration `0009`, `sourcing.anomaly_signals`, and `analytics_sourcing.v_anomaly_signals`.
- Absence of M4 implementation artifacts: no `anomaly`/`anomaly_runtime`/`anomaly_evaluation`/`anomaly_reproducibility` packages, no `config/anomaly_thresholds.yaml`, no `config/anomaly_evaluation.yaml`, no `data/synthetic/generator.py`, no `data/synthetic/manifest.json` or `README.md`, no `evaluation/ml/evaluate_anomalies.py`, and no `synthetic_sourcing` source or validation registration.
- Presence of the approved SDDs, the approved `004` plan/tasks amendment making `params.yaml` canonical, the decision register, and the `006` closure record in the candidate register.
- The existing `.gitignore` rules for tracked synthetic metadata and ignored generated data/MLflow stores.
- The absence of a D-04 gate record (expected until the `001` assessment and human decision).
- Secret hygiene: no credentials or connection strings in tracked configuration.

Stage 0 must not modify application behavior.

---

## 3. Approved Feature Set & Stage Mapping

Only the approved feature set is executable work. `006-anomaly-api-surface` is not a separate feature: its API, view, permissions, filters, and ordering are specified in `003` and recorded as folded in the candidate register.

| Feature ID | Feature | Approved SDD location | Required stage(s) | Dependencies | Status |
|---|---|---|---|---|---|
| `001-data-foundation` | Historical synthetic dataset and data suitability assessment | `m4/001-data-foundation/` | 1 | M2 curated entities and M3 ingestion | Implemented (Stage 1) |
| `002-deterministic-baselines` | Deterministic anomaly baselines for price, lead-time, and response-time deviation | `m4/002-deterministic-baselines/` | 2 | `001`; M3 KPI engine semantics | Implemented (Stage 2) |
| `003-anomaly-persistence` | Anomaly result schema, detection job, read API, and analytical view | `m4/003-anomaly-persistence/` | 3 | `002` | Implemented (Stage 3) |
| `004-ml-evaluation` | Offline Isolation Forest evaluation against deterministic baselines | `m4/004-ml-evaluation/` | 4 | `001`, `002`, recorded D-04 decision; `005` canonical `params.yaml` contract | Implemented (Stage 4) |
| `005-ml-reproducibility` | Canonical hyperparameters and opt-in local MLflow tracking | `m4/005-ml-reproducibility/` | 4 (Task 1.1) and 5 (Task 1.2+) | Stage 4 activation (at least one approved result envelope); Stage 4 executes Task 1.1 `params.yaml` as a prerequisite | Implemented (Stage 5) |
| `006-anomaly-api-surface` | Anomaly signals through the existing API pattern and analytical views | Folded into `003` | 3 | `003` | **Closed — folded into `003`; no separate SDD** |

**Conditional activation rule.** `004` and `005` are not automatic. A recorded D-04 decision that approves no use case closes the ML evaluation path with deterministic baselines as the operational output. `004` is conditional on the D-04 decision and evaluability; `005` is conditional on Stage 4 producing at least one result envelope for a D-04-approved use case. `005` Task 1.1 (`params.yaml`) is executed in Stage 4 only after at least one approved use case is confirmed evaluable, as a prerequisite to `004` fitting; it is not `005` activation. Stage 5 activates only when the approved result envelope exists. For M4, D-04 approved all three use cases and Stage 4 produced approved result envelopes, so both conditional features activated and completed.

---

## 4. Stage Index

| Stage | Name | Gate (one line) | Falsification |
|---|---|---|---|
| 0 | Pre-Implementation Verification & Dependency Check | Clean baseline, tooling, database at `0008`, approved SDDs/decisions, and execution authorization verified with no blockers | None — baseline inspection |
| 1 | Synthetic Data Foundation & Suitability Assessment (`001`) | Deterministic dataset ingests with manifest parity and edge cases; per-use-case suitability assessment filed; no `src/` change | None beyond feature-level determinism, parameter-hash, partial-write, and config-rejection tests |
| 2 | Deterministic Baseline Engine (`002`) | Catalog loads `2.5 / 20 / category_then_insufficient`; all three use cases classify deterministically with window, fallback, severity, and zero-SD evidence | None beyond feature-level boundary and negative tests |
| 3 | Anomaly Persistence, Detection Job & Signal API (`003`, includes folded `006`) | `0009` is reversible; snapshot replacement, idempotency, worker, view, API, and permissions pass; no ML or exception-workflow columns | None beyond migration round-trip, role-isolation, concurrency, rollback, and replay tests |
| 4 | D-04 Gate & ML Candidate Evaluation (`004`) — conditional | D-04 decision recorded; if activated, `004` report carries per-use-case verdicts and provenance and `params.yaml` is present; if not, deterministic-only/`NOT_EVALUATED` closure is recorded | None beyond feature-level gate, label, metric, and undefined-metric tests |
| 5 | ML Reproducibility & Tracking (`005`) — conditional | If activated, canonical `params.yaml`, local MLflow run ID, complete metadata, and fail-closed tracking pass; if not, no changes and closure recorded | None beyond feature-level local-store, tracking-failure, and untracked-parity tests |
| 6 | Integrated Acceptance & One-Time Falsification | End-to-end chain reconciles to independently recomputed expectations; one persisted signal mutation is detected and restored; exit criteria 1–6 evidenced | **Single cross-layer falsification:** mutate one persisted anomaly signal after a clean run, prove the reconciliation fails locally, restore, and pass |
| 7 | ADR Consolidation & Phase Sign-Off | ADRs reconciled, 12-item PIR complete, exit criteria evidenced, and M4 signed off | None — reconciliation and sign-off stage |

Falsification is selective. Stage 6 contains the single planned, independent cross-layer failure injection. Stages 1–5 rely on their feature-level negative, boundary, rollback, and failure tests; the plan does not repeat an identical falsification in every stage.

---

## 5. Feature-Level SDD Integration

Every feature follows: **specification → human approval → plan → tasks → implementation → validation.** The phase sequence does not replace feature-level task order.

| SDD | Owns | Stage assignment |
|---|---|---|
| `001` | Synthetic generator, manifest, source/validation configuration, ingestion evidence, data suitability assessment | Stage 1 |
| `002` | Threshold catalog, pure anomaly domain package, measures, baseline, classification, engine, evidence | Stage 2 |
| `003` | Migration `0009`, signal store, detection handler, submission, read store, API routes, `v_anomaly_signals`, grants, and the folded `006` surface | Stage 3 |
| `004` | D-04 gate consumption, offline dataset/baseline/model adapters, metrics and threshold verdicts, deterministic report | Stage 4 (conditional) |
| `005` | Canonical `params.yaml`, activation predicate, local-store guard, opt-in MLflow tracking, run record | Stage 4 (Task 1.1 `params.yaml`, only when evaluable) and Stage 5 (Task 1.2+ tracking, conditional on Stage 4 activation) |
| `006` | No separate SDD; API/view scope is owned by `003` FR-AP-05/06 and FR-AP-21–24, AC-03 and AC-12–13 | Stage 3 |
| Phase-level | Integrated acceptance, one-time falsification, PIR, ADR consolidation, sign-off | Stages 6–7 |

Several feature plans record a provisional stage reference inherited from the implementation plan. This Execution Plan is authoritative for phase-level stage assignment; no feature contract is changed by that sequencing.

**Stage 4 sequencing constraint (resolved).** The approved `004` plan/tasks amendment (2026-12-15) already makes `params.yaml` the canonical hyperparameter source, consumed read-only by `004`. Stage 4 resolved the temporal ordering as follows: implement and fixture-test `004`; confirm at least one approved use case is evaluable; only then populate `params.yaml` as `005` Task 1.1; run the `004` evaluation; and proceed to Stage 5, which activated tracking only after approved result envelopes existed. Stage 4 did not add `mlflow`, implement the reproducibility package, or add the `--track` mode; those were Stage 5 actions. No `params.yaml` or MLflow change occurred when no use case was approved or evaluable. This treated `005` Task 1.1 as a gated prerequisite to the evaluation that determines activation, not as activation itself.

### Conditional closure rules (Stages 4–5)

| Condition | Stage 4 outcome | Stage 5 outcome | `params.yaml` / MLflow |
|---|---|---|---|
| D-04 approves no use case | Deterministic-only closure; no `004` code or training/scoring | No-change closure; no `005` code | No `params.yaml`; no MLflow |
| D-04 approves use case(s), none evaluable | `004` report with `NOT_EVALUATED` and reasons; no training/scoring | No-change closure; no `005` code | No `params.yaml`; no MLflow |
| D-04 approves at least one evaluable use case | `004` evaluation report with per-use-case outcomes; `params.yaml` populated via `005` Task 1.1 | Activates when at least one approved result envelope exists; adds local tracking | `params.yaml` canonical; MLflow only when Stage 5 activates |
| `004` evaluation fails before an approved envelope | Stage gate fails; revert `params.yaml`; remediate or reopen the decision | Blocked until Stage 4 passes | Reverted; no MLflow |

---

## 6. Implementation Stages

### Stage 0 — Pre-Implementation Verification & Dependency Check

**Goal**

Establish a verified M4 starting point: repository, tooling, PostgreSQL state, approved decisions and SDDs, and the D-04 gate state are ready.

**Inputs / dependencies**

- M3 sign-off, approved M4 decisions and SDDs, approved Execution Plan, and explicit M4 execution authorization.

**Actions**

1. Verify branch, HEAD, clean working tree, and that commits since the M3 sign-off are documentation-only.
2. Verify Python/`uv`, `uv lock --check`, Docker, Compose, and Git.
3. Run the baseline quality gates: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, `uv run pytest`.
4. Verify PostgreSQL 16 is reachable at `0008_report_validation_correlation`, with no `0009`, no `sourcing.anomaly_signals`, and no `analytics_sourcing.v_anomaly_signals`.
5. Confirm approved SDDs `001`–`005`, the `004` hyperparameter-source amendment, the decision register, the `006` closure, and that the feature task dependencies are internally consistent.
6. Confirm the expected absence of M4 implementation artifacts and the D-04 gate record.
7. Verify `.gitignore` rules for tracked synthetic metadata and ignored generated data/MLflow stores; verify no secrets are tracked.
8. Record Stage 0 evidence in `verification/stage_0_verification.md`.

**ADR Implements/Amends**

None. Verification stage only.

**Falsification**

None. Baseline inspection is sufficient.

**Gate**

- Working tree is clean and matches the expected baseline.
- All baseline quality gates and the full M1–M3 suite pass; skips are explained.
- PostgreSQL is at `0008` with no M4 migration, table, or view present.
- All approvals exist, the D-04 gate state is recorded, and Stage 0 evidence is filed.

**Gate Status**

**Passed ✅ (2026-12-15)** — evidence in [`verification/stage_0_verification.md`](verification/stage_0_verification.md). Stage 1 unblocked, subject to explicit authorization.

---

### Stage 1 — Synthetic Data Foundation & Suitability Assessment (`001`)

**Goal**

Produce a deterministic, clearly synthetic 18-month dataset with labelled anomalies and documented limitations, ingest it through the existing pipeline, and file the per-use-case suitability assessment that the human D-04 decision depends on.

**Inputs / dependencies**

- Stage 0 passed; SDD `001` approved.

**Actions**

1. Verify or complete the `.gitignore` negations so the generator, README, and manifest are trackable while generated CSVs stay ignored (`001` Phase 0). The draft baseline already contains these rules; adjust only if Stage 0 finds a gap.
2. Add the `synthetic_sourcing` CSV source and its five validation mappings; test configuration coverage and existing-source compatibility (`001` Phase 1).
3. Implement the generator: typed parameters, supplier/requisition/quote/PO/delivery chain, bounded quality edge cases, labelled anomaly injection, deterministic writers, canonical manifest, and README (`001` Phase 2).
4. Run the generator with defaults, stage only the manifest and metadata for the authorized commit, and prove byte-identical regeneration and parameter-hash sensitivity.
5. Ingest the five CSVs through the real file endpoint and worker on a disposable PostgreSQL 16 database; verify curated counts, provenance, idempotent replay, and the thin-supplier/category-fallback and `INSUFFICIENT_DATA` inputs (`001` Phase 3).
6. Author `data_suitability_assessment.md` from the manifest and recorded queries, with one section per use case, the four D-04 questions, explicit verdicts, the synthetic-data caveat, and the manifest hash (`001` Phase 4).
7. Run static gates and the full suite, verify the diff matches the change map (no `src/`, migration, route, permission, or module-manifest change), and file `verification/001_data_foundation_verification.md` (`001` Phase 5).

**ADR Implements/Amends**

- ADR-002 — Domain-oriented business modules (the synthetic source, validation mappings, and dataset contract remain Sourcing-owned; no Platform Core change).

**Falsification**

None beyond SDD `001`'s determinism, parameter-hash, partial-write, malformed-config, and expected-valid-quarantine tests. Stage 6 contains the single phase-level failure injection.

**Gate**

- Two identical generator runs are byte-identical; a parameter change alters the hash.
- Composition, anomaly rates, severity/magnitude, and every declared edge case are asserted.
- Five-file ingestion matches the manifest counts and carries `synthetic_sourcing` provenance; replay is idempotent.
- The suitability assessment is complete, cites the manifest hash, and states that it does not authorize ML.
- No `src/`, migration, route, permission, or module-manifest change; Ruff, Mypy, and Pytest pass; Stage 1 evidence filed.

**Gate Status**

**Passed ✅ (2026-12-16)** — evidence in [`verification/001_data_foundation_verification.md`](verification/001_data_foundation_verification.md). Stage 2 unblocked, subject to explicit authorization.

---

### Stage 2 — Deterministic Baseline Engine (`002`)

**Goal**

Implement the approved statistics-based rolling baseline and deterministic classification for the three use cases as a pure, configurable, independently testable Sourcing capability.

**Inputs / dependencies**

- Stage 1 passed; SDD `002` approved.

**Actions**

1. Define the immutable anomaly domain types and result/evidence records (`002` Phase 1.1).
2. Add `config/anomaly_thresholds.yaml` with the approved `2.5` multiplier, `20` minimum samples, and `category_then_insufficient` fallback; implement the atomic catalog loader with catalog hash and detection version (`002` Phase 1.2–1.3).
3. Implement the three use-case measures and eligibility checks; test missing inputs, zero quote amount, and currency mismatch exclusions (`002` Phase 2.1–2.2).
4. Implement the trailing 12-month window, supplier-to-category resolution, mean/sample-SD baseline, strict threshold classification, severity bands, and zero-SD rules (`002` Phase 2.3–2.4).
5. Implement the engine facade and result assembly with deterministic ordering and evidence (`002` Phase 2.5); test window boundaries, fallback, threshold equality, severity boundaries, traceability, and repeatability (`002` Phase 2.6–2.8).
6. Run static gates and the full suite, verify no storage/network/clock/runtime dependency, and file `verification/002_deterministic_baselines_verification.md` (`002` Phase 3).

**ADR Implements/Amends**

- ADR-009 — Deterministic business decisions (thresholds, baselines, and classifications are deterministic, versioned, and auditable).
- ADR-002 — Domain-oriented business modules (threshold catalog and classification logic remain in Sourcing).

**Falsification**

None beyond SDD `002`'s boundary, fallback, malformed-catalog, zero-SD, and strict-threshold negative tests. Stage 6 contains the single phase-level failure injection.

**Gate**

- The shipped catalog loads with `2.5 / 20 / category_then_insufficient` for all three use cases; invalid configuration fails atomically with sanitized diagnostics.
- Each measure, eligibility exclusion, 12-month window boundary, supplier/category fallback, threshold boundary, severity band, and zero-SD case is asserted.
- Results include all required fields, evidence, detection method/version, and stable ordering; repeated calls are identical.
- No database, network, clock, persistence, route, or runtime wiring change; Ruff, Mypy, and Pytest pass; Stage 2 evidence filed.

**Gate Status**

**Passed ✅ (2026-12-16)** — evidence in [`verification/002_deterministic_baselines_verification.md`](verification/002_deterministic_baselines_verification.md). Stage 3 unblocked, subject to explicit authorization.

---

### Stage 3 — Anomaly Persistence, Detection Job & Signal API (`003`, includes folded `006`)

**Goal**

Persist deterministic anomaly signals authoritatively, run detection as an idempotent worker job, and expose the signals through the approved read API and read-only analytical view without introducing ML or exception-workflow behavior.

**Inputs / dependencies**

- Stage 2 passed; SDD `003` approved; folded `006` surface owned by `003`.

**Actions**

1. Create migration `0009_sourcing_anomaly_signals` with the D-03 table, checks, natural-key uniqueness, indexes, `analytics_sourcing.v_anomaly_signals`, and `bopf_bi_reader` view-only grants; test upgrade/downgrade, exact columns/types, and no changes to prior objects (`003` Phase 1.1–1.2).
2. Add the table metadata mirror and update analytics migration inventory/head expectations (`003` Phase 1.3).
3. Implement curated extraction for the three use cases using existing `read_curated_inputs` and `kpi.facts` eligibility semantics; test exclusions, category/origin mapping, and `002` observation parity (`003` Phase 2).
4. Implement the transactional month-snapshot store, advisory lock, natural-key upsert preserving `signal_id`, stale deletion, replay summary, and rollback behavior; test concurrency and method coexistence (`003` Phase 3.1–3.2).
5. Implement and register the `sourcing.anomaly_detection` handler, the idempotent submission service, and error mapping; test payload validation, all classifications, evidence lineage, permanent/transient failures, and replay no-rewrite (`003` Phase 3.3–3.6).
6. Add anomaly schemas, the filtered/ordered read store, the `GET /api/v1/sourcing/anomaly-signals` and `POST /api/v1/sourcing/anomaly-detections` routes, and module wiring; test permissions, pagination, filters, ordering, status codes, and empty pages (`003` Phase 4).
7. Run static gates, focused and full suites, verify no ML/exception-workflow columns or runtime side effects, and file `verification/003_anomaly_persistence_verification.md` (`003` Phase 5).

**ADR Implements/Amends**

- ADR-002 — Domain-oriented business modules (signal schema, detection logic, and API remain Sourcing-owned).
- ADR-003 — PostgreSQL as primary application database (authoritative `sourcing.anomaly_signals` table and reversible migration).
- ADR-005 — Independent Python worker process (detection executes through the registered worker handler, not inline in the API).
- ADR-010 — Curated analytical read models (`analytics_sourcing.v_anomaly_signals` is a read-only derived view; the table remains authoritative).

**Falsification**

None beyond SDD `003`'s migration round-trip, BI-role isolation, concurrent-writer, rollback, stale-deletion, and replay tests. Stage 6 contains the single phase-level failure injection.

**Gate**

- `0009` upgrades from `0008` and downgrades cleanly; the table, view, grants, and prior-object inventory are correct.
- Detection runs only through the worker; snapshot replacement is transactional, idempotent, and preserves `signal_id`; replay does not rewrite rows.
- `GET` requires `sourcing.read`; `POST` requires `sourcing.report`; pagination, filters, ordering, and `422` behavior match the approved contract.
- `bopf_bi_reader` can read the view and cannot read the table; no ML columns, exception-workflow columns, or operational side effects exist.
- Ruff, Mypy, and Pytest pass; Stage 3 evidence filed.

**Gate Status**

**Passed ✅ (2026-12-17)** — evidence in [`verification/003_anomaly_persistence_verification.md`](verification/003_anomaly_persistence_verification.md). Stage 4 subsequently passed on 2026-12-17 under the recorded D-04 decision.

---

### Stage 4 — D-04 Gate & ML Candidate Evaluation (`004`) — conditional

**Goal**

Record the human D-04 decision and, only for approved and evaluable use cases, evaluate the approved Isolation Forest candidate offline against the deterministic baselines. If no use case is approved, close with a recorded deterministic-only outcome and introduce no `004` code or `params.yaml` change. If use cases are approved but none is evaluable, `004` records `NOT_EVALUATED` for each and no `params.yaml` change occurs.

**Inputs / dependencies**

- Stages 1–3 passed; `001` suitability assessment; recorded D-04 decision; SDD `004` approved; D-05 threshold approved; recorded owner approval of the Stage 4 sequencing interpretation (or an approved `005` amendment).

**Actions**

1. Verify `004-ml-evaluation/d04_approval.json` exists, carries an approval reference and date, and names a subset (possibly empty) of the three supported use cases. An absent record blocks the stage; it is not treated as a do-not-proceed decision. An explicitly empty approved list is a recorded do-not-proceed decision. The evaluator's runtime absent/empty closure behavior remains the feature contract; this execution gate additionally requires the human decision to be recorded.
2. If the recorded decision approves no use case: file a deterministic-only closure in `verification/004_ml_evaluation_verification.md`, record that `004` and `005` are not activated, and confirm no `004` code, training/scoring, `params.yaml`, or MLflow change was introduced. Proceed to Stage 5 for a no-change closure.

   **Conditional disposition.** The candidate register dispositions `004` as proceeding only if the data gate passes. When D-04 approves no use case, this phase-level closure record satisfies the deterministic-only outcome and the `004` package is not implemented. The `004` spec's FR-ML-02 runtime closure remains the feature contract when `004` is implemented; this plan does not implement it solely to produce a no-approval report. Implementing `004` despite a do-not-proceed decision would activate a conditional feature without an approved use case and requires explicit approval before Stage 4.

3. If at least one use case is approved, implement the `004` domain types, evaluation configuration, atomic gate/config loader, dataset/label adapter, baseline adapter, candidate model adapter, metrics/threshold logic, evaluator, deterministic report renderer, and offline CLI, using fixture parameters for implementation tests (`004` Phases 1–3). Do not run the real model yet.
4. Preflight evaluability for each approved use case using the `004` dataset/label and baseline adapters: at least one eligible labelled matched record and at least one detection month with a full trailing 12-month window. This step does not require model hyperparameters.
5. If no approved use case is evaluable: run the `004` evaluator to produce `evaluation_report.md` with `NOT_EVALUATED` and a documented reason for each approved use case; introduce no `params.yaml` or MLflow change. File the closure in `verification/004_ml_evaluation_verification.md` and proceed to Stage 5 for a no-change closure.
6. If at least one approved use case is evaluable, execute `005` Task 1.1: populate `params.yaml` with `isolation_forest.n_estimators: 100` and `isolation_forest.contamination: "auto"` as the canonical source. Do not add `mlflow`, implement tracking, or add the `--track` mode; those are Stage 5. If the subsequent `004` evaluation fails before producing any approved result envelope, revert the `params.yaml` change before remediation or closure.
7. Run the `004` evaluation for the evaluable approved use cases, with `params.yaml` hyperparameters read read-only, manifest labels used only for scoring, and the candidate fitted only on each detection month's trailing 12-month window. Produce `evaluation_report.md` with per-use-case outcomes, confusion counts, precision/recall/F1, threshold checks, exclusions, provenance, and the synthetic-data/no-integration limitation (`004` Phase 4.1).
8. Verify deterministic rerun, no label leakage, no detection-month fitting, no operational side effects, and the approved threshold behavior; run the `004` static gates, focused and full suites, and scope checks (`004` Phase 4.2–4.5).
9. File `verification/004_ml_evaluation_verification.md`.

**ADR Implements/Amends**

- ADR-009 — Deterministic business decisions (the deterministic baseline remains authoritative; the ML candidate is evaluated, never substituted).
- ADR-012 — Infrastructure expansion by evidence (offline evaluation uses the existing optional `ml` extra; no new runtime infrastructure).
- ADR-013 — Human validation for consequential AI outputs (evaluation results surface for a separate human decision; no operational integration or automated action).
- ADR-002 — Domain-oriented business modules (evaluation logic and reporting remain Sourcing-owned without Platform Core coupling).

**Falsification**

None beyond SDD `004`'s malformed/absent gate, unmatched or duplicate label, undefined-metric, label-leakage, and no-side-effect tests. Stage 6 contains the single phase-level failure injection.

**Gate**

- The D-04 decision is recorded and the approved set matches the gate record.
- If no use case is approved: the closure record states no `004` code, training/scoring, `params.yaml` change, or MLflow run, and deterministic-only output.
- If use cases are approved but none is evaluable: `004` records `NOT_EVALUATED` with a reason for each, no model training or scoring occurs, and no `params.yaml` or MLflow change exists.
- If activated: every approved use case has an outcome; evaluable use cases carry `CLEARS_THRESHOLD` or `DOES_NOT_CLEAR_THRESHOLD`, and approved but non-evaluable use cases are recorded `NOT_EVALUATED` with a reason. Required metrics, exclusions, threshold checks, provenance, and limitations are present; identical declared inputs rerun identically.
- `params.yaml` is populated with the canonical hyperparameters only when the `004` evaluation is activated (at least one approved use case is evaluable); at Stage 4 completion, no `mlflow` dependency, tracking package, or `--track` mode existed (added only in Stage 5).
- No operational ML integration, schema/API/worker change, DVC/MLflow use, label leakage, or detection-month fitting.
- Ruff, Mypy, and Pytest pass; Stage 4 evidence filed.

**Gate Status**

**Passed ✅ (2026-12-17)** — activation held. D-04 decision `owner-decision-2026-12-17-d04` (2026-12-17) approved `price_deviation`, `lead_time`, and `response_time`; all three were evaluable and produced result envelopes. [`evaluation_report.md`](004-ml-evaluation/evaluation_report.md) records all three outcomes as `DOES_NOT_CLEAR_THRESHOLD`, so deterministic baselines remain operational and no ML integration is authorized. `params.yaml` holds the canonical hyperparameters (`n_estimators: 100`, `contamination: "auto"`). Evidence in [`verification/004_ml_evaluation_verification.md`](verification/004_ml_evaluation_verification.md).

---

### Stage 5 — ML Reproducibility & Tracking (`005`) — conditional

**Goal**

When Stage 4 produced at least one result envelope for a D-04-approved use case, add opt-in, local-only MLflow tracking with complete provenance for the already-canonical `params.yaml` hyperparameters. When Stage 4 did not produce an approved result envelope, record a no-change closure.

**Inputs / dependencies**

- Stage 4 complete in its recorded activation state; at least one `004` result envelope for a D-04-approved use case for activation; SDD `005` approved; D-06 scope approved.

**Actions**

1. Evaluate the activation predicate: at least one `004` result envelope for a D-04-approved use case. If none exists, record closure in `005-ml-reproducibility/tracking_record.md` and `verification/005_ml_reproducibility_verification.md`; introduce no MLflow dependency, package, CLI flag, or `params.yaml` change. Confirm any Stage 4 `params.yaml` change was reverted when no approved envelope exists.
2. If activated: add `mlflow` only to the optional `ml` extra and lockfile (`005` Phase 1.2). No runtime dependency or import.
3. Implement the `anomaly_reproducibility` package: activation predicate, local-store path guard, `RunTracker` protocol, lazy MLflow file-store adapter, complete-run content mapping, and fail-closed cleanup (`005` Phase 2).
4. Add the opt-in `--track` mode to `evaluation/ml/evaluate_anomalies.py`; preserve default untracked behavior and report content (`005` Phase 3.1).
5. Test parameter contract, dependency scope, activation/closure, local-path acceptance and remote-URI rejection, tracked content, undefined-metric representation, failure cleanup, untracked parity, and no-DVC/no-runtime boundaries (`005` Phases 1.3 and 3.2).
6. Run a tracked evaluation against a disposable local store; record the run identifier, effective parameters, per-use-case metrics/verdicts, provenance, and report artifact in `tracking_record.md` (`005` Phase 4.1).
7. Run static gates, focused and full suites, and no-DVC/no-runtime scope checks; file `verification/005_ml_reproducibility_verification.md` (`005` Phases 4.2–4.5).

**ADR Implements/Amends**

- ADR-014 — DVC and MLflow introduced conditionally (MLflow only, local file store, DVC remains deferred).
- ADR-012 — Infrastructure expansion by evidence (MLflow is scoped to ML/development tooling, not runtime infrastructure).
- ADR-002 — Domain-oriented business modules (reproducibility tooling supports the Sourcing ML workflow without Platform Core coupling).

**Falsification**

None beyond SDD `005`'s local-store guard, tracking-failure cleanup, activation/closure, undefined-metric, and tracked-vs-untracked parity tests. Stage 6 contains the single phase-level failure injection.

**Gate**

- The activation state is recorded; if not activated, no MLflow dependency, package, CLI flag, or `params.yaml` change exists.
- If activated: `params.yaml` is canonical (populated in Stage 4); `mlflow` is only in the optional `ml` extra; the store is local and Git-ignored; one complete run records params, seed, provenance, per-use-case metrics/verdicts, and the report artifact; the run identifier is in `tracking_record.md`.
- Tracking failures fail closed with a sanitized diagnostic and no completed run identifier; untracked evaluation remains unchanged.
- No DVC initialization, remote/server store, model registry, runtime import, schema/API/worker change, or operational side effect.
- Ruff, Mypy, and Pytest pass; Stage 5 evidence filed.

**Gate Status**

**Passed ✅ (2026-12-17)** — activated by three approved result envelopes from Stage 4. `mlflow` was added only to the optional `ml` extra; local file-backed run `384f6c70160044c6af6cc68be2a6fbf1` recorded complete parameters, provenance, 57 metrics, per-use-case outcomes (`DOES_NOT_CLEAR_THRESHOLD` for all three), and the `evaluation_report.md` artifact in Git-ignored `mlruns/`. No model binaries or registry entries were created; DVC remains deferred. Evidence in [`tracking_record.md`](005-ml-reproducibility/tracking_record.md) and [`verification/005_ml_reproducibility_verification.md`](verification/005_ml_reproducibility_verification.md).

---

### Stage 6 — Integrated Acceptance & One-Time Falsification

**Goal**

Prove the whole chain — synthetic data → ingestion → deterministic detection → persistence → view/API — against independently recomputed expectations on a disposable PostgreSQL 16 database, verify the conditional ML evidence matches the activation state, and prove the acceptance gate detects a deliberately introduced persisted-signal error.

**Inputs / dependencies**

- Stages 1–5 complete in their recorded activation states; all stage evidence filed.

**Actions**

1. Run the end-to-end chain on a disposable database: generate the dataset, ingest the five CSVs through the real endpoint and worker, submit `sourcing.anomaly_detection` for a fixed month, await the worker, and read the resulting signals through both the API and `analytics_sourcing.v_anomaly_signals`.
2. Recompute expected classifications from the curated rows for the same month and use cases using the `002` engine; compare entity keys, classifications, severity, baseline basis, method/version, and evidence lineage to the persisted and API rows. Verify manifest labels align to eligible records and that no eligible record is silently dropped. Do not require the deterministic baseline to detect every labelled anomaly; baseline false negatives are a measured quality outcome, not a pipeline failure.
3. Verify replay/idempotency, snapshot replacement, API filters/ordering/pagination, and `bopf_bi_reader` view-only isolation.
4. Verify the conditional evidence: if `004`/`005` activated, confirm the evaluation report's outcomes, metrics, provenance, deterministic rerun, tracked run identifier, and complete metadata; if not activated, confirm the closure record, the absence of a real evaluation run, `params.yaml`, or MLflow changes, and — when no use case was approved — the absence of `004`/`005` code.
5. Check phase exit criteria 1–6 against the filed evidence and record the acceptance matrix.
6. **One-time falsification:** after a clean acceptance run, update exactly one persisted `sourcing.anomaly_signals` row in the disposable database by changing a field the reconciliation assertion checks — for example, change one `classification` from `NORMAL` to `ANOMALY`. Re-run only the reconciliation assertion and confirm it fails with a localized discrepancy identifying the mutated signal and no unrelated failures. Restore the original value or re-run the detection job to replace the snapshot, then re-run the clean acceptance and confirm it passes.
7. Record the acceptance matrix, falsification before/after values, exact failing assertion, restored pass, and residual risks in `verification/stage_6_integrated_acceptance_verification.md`.
8. Run the final quality gates.

**ADR Implements/Amends**

None new. This stage verifies the implemented decisions end to end.

**Falsification**

The single phase-level exercise described in Action 6. It must be independent of the acceptance harness's own fixtures: mutate persisted state after a clean run, not the oracle or expected-results fixture. Record the before/after values, the SQL, and the exact failing assertion. If the mutation does not produce a localized failure, Stage 6 fails. Restore the state and prove the clean run passes before closing the stage.

**Gate**

- The end-to-end chain passes on migrated PostgreSQL 16 with manifest-parity ingestion, deterministic detection, persistence, API/view reads, replay, and role isolation.
- Persisted/API/view rows reconcile to the recomputed expectations; exclusions are explained and counted; manifest labels align to eligible records; baseline false negatives are reported, not treated as pipeline failures.
- Conditional `004`/`005` evidence matches the recorded activation state; no operational ML integration exists.
- The one-time falsification produced the expected localized failure; the restored clean run passes.
- Phase exit criteria 1–6 have executable evidence; no undocumented deviation remains.
- Ruff, Mypy, and Pytest pass; Stage 6 evidence filed.

**Gate Status**

**Passed ✅ (2026-12-18)** — the disposable PostgreSQL 16 acceptance run ingested all five synthetic CSVs, executed the detection worker, reconciled 63 persisted/API/view signals to independent `002` recomputation, verified replay/filter/pagination and `bopf_bi_reader` isolation, and confirmed the conditional ML activation evidence. The one-time persisted classification mutation produced exactly one localized reconciliation discrepancy and passed again after restoration. Evidence in [`verification/stage_6_integrated_acceptance_verification.md`](verification/stage_6_integrated_acceptance_verification.md).

---

### Stage 7 — ADR Consolidation & Phase Sign-Off

**Goal**

Close the loop between decided → built → verified → recorded and confirm M5 entry conditions before any subsequent phase begins.

**Inputs / dependencies**

- Stages 0–6 passed; Stage 4 and/or Stage 5 may be recorded as not activated; all stage evidence filed.

**Actions**

1. Reconcile ADR-002, ADR-003, ADR-005, ADR-009, ADR-010, ADR-012, ADR-013, and ADR-014 with the M4 implementation notes in `system_design.md`; propose a new ADR only if evidence forced a material architectural shift.
2. Complete the 12-item Post-Implementation Review register in `implementation_plan.md` §8 with evidence and dispositions.
3. Resolve or formally accept every finding; confirm no scope drift against the approved decisions and the `006` closure.
4. Verify phase exit criteria 1–6 against filed evidence; confirm the D-04, D-05, and D-06 activation states are recorded.
5. Update the phase status in `implementation_plan.md` and the roadmap; record M5 entry readiness, including the stable anomaly signal schema and its business context.
6. Obtain explicit project-owner M4 sign-off in `verification/stage_7_verification.md`.

**ADR Implements/Amends**

None new; consolidates ADR-002, ADR-003, ADR-005, ADR-009, ADR-010, ADR-012, ADR-013, and ADR-014.

**Falsification**

None. Reconciliation and sign-off stage.

**Gate**

- All stages passed; Stage 4 and/or Stage 5 may have a recorded not-activated closure; all evidence is filed.
- The 12-item PIR is complete, with every material finding satisfied or explicitly dispositioned.
- ADRs are reconciled; no undocumented deviation remains.
- Phase exit criteria 1–6 have reproducible evidence; the deterministic-only or `NOT_EVALUATED` outcome, if applicable, is recorded as a valid phase result.
- The phase status and roadmap are updated, M5 entry readiness is recorded, and explicit owner sign-off is filed.
- No subsequent phase begins until this gate passes.

**Gate Status**

**Passed ✅ (2026-12-18).** ADR-002/003/005/009/010/012/013/014 are reconciled to the M4 implementation; all 12 PIR items are dispositioned; exit criteria 1–6 have filed evidence; M5 readiness and limitations are recorded; project-owner sign-off is filed in [`verification/stage_7_verification.md`](verification/stage_7_verification.md). This does not authorize M5 work.

---

## 7. Global Execution Controls & Change Handling

1. **80% rule:** if confidence in a formula, statistical behavior, migration, configuration, or evaluation protocol is below 80%, stop and ask; do not guess.
2. **Stop-the-line:** any unexpected failure, regression, or schema mismatch halts the affected stage; preserve evidence, diagnose the root cause, fix the defect, re-verify, then resume. Never push past a broken test.
3. **Change protocol:** if implementation surfaces a required architectural, contractual, interface, or scope change, stop and record *original decision / new evidence / proposed change / downstream impact / recommendation / operator decision*; update `implementation_plan.md`, obtain approval, update affected SDDs, then resume.
4. **Conditional activation control:** D-04 must be recorded before Stage 4. Stage 4 executes `005` Task 1.1 (`params.yaml`) only after at least one approved use case is confirmed evaluable; it does not add MLflow or implement tracking. Stage 5 activates only when Stage 4 produces at least one result envelope for a D-04-approved use case. If no use case is approved, Stage 4 files a deterministic-only closure and introduces no `004`/`005` code or `params.yaml` changes; Stage 5 files a no-change closure. If use cases are approved but none is evaluable, `004` records `NOT_EVALUATED`, no `params.yaml` is retained, and Stage 5 files a no-change closure.
5. **Scope guard:** no operational ML integration (no ML signals in `sourcing.anomaly_signals`, no inference service, no model registry), no M5 narrative/LLM work, no M6 exception workflow, no n8n, no UI, no real supplier data, no DVC initialization, no MLflow server/remote store, and no new runtime dependency.
6. **Migration discipline:** one Alembic head at a time; `0009` is the only M4 migration; update migration inventory/head expectations; verify downgrade before the next stage lands.
7. **Data discipline:** the synthetic source is isolated from `erp_master_data`; generated CSVs stay Git-ignored; only the generator, README, and manifest are committed; labels remain in the manifest and never enter operational tables; missing values are never fabricated.
8. **ML discipline:** `params.yaml` is the single canonical hyperparameter source; labels are scoring-only; detection-month records are never used for fitting; undefined metrics fail closed; `CLEARS_THRESHOLD` does not authorize operational integration; the synthetic-data limitation is explicit.
9. **Evidence discipline:** each stage files `verification/<record>.md` with commands, outputs, values, skips, and limitations; a gate cannot pass on an unrecorded claim.
10. **Secret hygiene:** no credentials, connection strings, tokens, or real personal/business data in tracked files, logs, MLflow runs, or reports.
11. **Commit discipline:** commits require explicit authorization; commits stay within the current stage and reference the governing SDD. Push, amend, and force-push require separate explicit authorization.
12. **Dependency discipline:** `mlflow` is added only to the optional `ml` extra; scikit-learn remains in the existing optional `ml` group; no ML package is imported by runtime API, worker, module registration, or startup paths.

---

## 8. Acceptance Evidence Checklist

| Evidence | Owner stage | Required | Filed record |
|---|---|---|---|
| Baseline, tooling, database, SDD/decision, and authorization verification | 0 | Yes | `verification/stage_0_verification.md` |
| Dataset manifest, generator/README, ingestion evidence, and per-use-case suitability assessment | 1 | Yes | `data/synthetic/manifest.json`; `001-data-foundation/data_suitability_assessment.md`; `verification/001_data_foundation_verification.md` |
| Deterministic catalog, engine, classification, and boundary evidence | 2 | Yes | `verification/002_deterministic_baselines_verification.md` |
| Migration `0009`, snapshot/idempotency, worker, view, API, and permission evidence | 3 | Yes | `verification/003_anomaly_persistence_verification.md` |
| D-04 decision record, `004` evaluation report, canonical `params.yaml`, and evaluation evidence | 4 | Yes | `004-ml-evaluation/d04_approval.json` (human-owned); `004-ml-evaluation/evaluation_report.md`; `verification/004_ml_evaluation_verification.md` |
| Canonical `params.yaml`, tracked run identifier, tracking record, and verification evidence | 5 | Yes | `005-ml-reproducibility/tracking_record.md`; `verification/005_ml_reproducibility_verification.md` |
| End-to-end acceptance matrix, one-time falsification before/after, and restored pass | 6 | Yes | `verification/stage_6_integrated_acceptance_verification.md` |
| PIR completion, ADR reconciliation, exit-criteria evidence, M5 readiness, and owner sign-off | 7 | Yes | `verification/stage_7_verification.md` |

### Phase exit criteria evidence map

| Exit criterion | Primary evidence | Stage |
|---|---|---|
| 1. Deterministic anomaly baselines implemented and tested for accepted use cases | `002` verification; Stage 6 acceptance matrix | 2, 6 |
| 2. Historical data suitability assessed and documented per use case | `001` suitability assessment and manifest | 1 |
| 3. Candidate ML models evaluated against baselines where justified | `004` evaluation report (all three approved use cases evaluated; all `DOES_NOT_CLEAR_THRESHOLD`) | 4 |
| 4. Model performance and limitations documented with appropriate metrics | `004` evaluation report; `005` tracking record with run `384f6c70160044c6af6cc68be2a6fbf1` | 4, 5 |
| 5. Only models with demonstrated measurable improvement considered for integration | `004` verdicts (no measured improvement; no integration authorized); Stage 7 sign-off | 4, 7 |
| 6. Use cases that do not satisfy data or performance requirements remain deterministic | `001` assessment; `004` report (all three remain deterministic); Stage 7 reconciliation | 1, 4, 7 |

---

## 9. Summary Table & Stage Record

### 9.1 Summary table

| Stage | Name | Primary deliverable | ADRs | Gate | Status |
|---|---|---|---|---|---|
| 0 | Pre-Implementation Verification & Dependency Check | Verified baseline, tooling, database, SDDs, decisions, and authorization | — | Baseline and approvals verified with no blockers | **Passed (2026-12-15)** |
| 1 | Synthetic Data Foundation & Suitability Assessment (`001`) | Generator, manifest, synthetic source, ingestion evidence, suitability assessment | 002 | Deterministic dataset, manifest parity, edge cases, assessment filed | **Passed (2026-12-16)** |
| 2 | Deterministic Baseline Engine (`002`) | Threshold catalog, pure anomaly package, three-use-case classifier | 002, 009 | Catalog, window, fallback, threshold, severity, and zero-SD evidence | **Passed (2026-12-16)** |
| 3 | Anomaly Persistence, Detection Job & Signal API (`003`, includes `006`) | Migration `0009`, store, handler, submission, read API, view, grants | 002, 003, 005, 010 | Reversible migration, snapshot/idempotency, worker, view/API, permissions | **Passed (2026-12-17)** |
| 4 | D-04 Gate & ML Candidate Evaluation (`004`) — conditional | D-04 decision record; evaluation report with per-use-case verdicts and provenance, or closure | 002, 009, 012, 013 | Recorded gate; per-use-case verdicts and provenance plus canonical `params.yaml`, or documented closure | **Passed (2026-12-17)** |
| 5 | ML Reproducibility & Tracking (`005`) — conditional | Local MLflow run record and complete metadata, or no-change closure | 002, 012, 014 | Complete local run and fail-closed tracking, or closure | **Passed (2026-12-17)** |
| 6 | Integrated Acceptance & One-Time Falsification | End-to-end acceptance matrix and falsification evidence | — | Chain reconciles; mutation detected; restored run passes | **Passed (2026-12-18)** |
| 7 | ADR Consolidation & Phase Sign-Off | PIR completion, ADR reconciliation, phase sign-off | — | All gates, findings, and exit criteria closed | **Passed (2026-12-18)** |

### 9.2 Stage record

| Stage | Status | Verification record | Notes |
|---|---|---|---|
| 0 | Passed (2026-12-15) | `verification/stage_0_verification.md` | Baseline, 1137 tests, PostgreSQL `0008`, approvals verified; no findings blocking Stage 1 |
| 1 | Passed (2026-12-16) | `verification/001_data_foundation_verification.md` | Dataset, generator, manifest, ingestion, and suitability assessment complete; assessment is the D-04 input and does not authorize ML |
| 2 | Passed (2026-12-16) | `verification/002_deterministic_baselines_verification.md` | Catalog, pure anomaly package, and deterministic classification complete; no persistence or runtime wiring |
| 3 | Passed (2026-12-17) | `verification/003_anomaly_persistence_verification.md` | Includes the folded `006` API/view surface; no ML or exception-workflow scope |
| 4 | Passed (2026-12-17) | `verification/004_ml_evaluation_verification.md` | D-04 approved all three use cases; all evaluable; all outcomes `DOES_NOT_CLEAR_THRESHOLD`; canonical `params.yaml` present |
| 5 | Passed (2026-12-17) | `verification/005_ml_reproducibility_verification.md` | Activated by three approved result envelopes; local run `384f6c70160044c6af6cc68be2a6fbf1` recorded; DVC remains deferred |
| 6 | Passed (2026-12-18) | `verification/stage_6_integrated_acceptance_verification.md` | Disposable PostgreSQL 16 chain reconciled; replay, filters, pagination, view isolation, and the single persisted-signal falsification/restored pass verified |
| 7 | Passed (2026-12-18) | `verification/stage_7_verification.md` | PIR and ADR reconciliation complete; explicit project-owner sign-off filed |

**Execution Plan status:** Approved — project-owner approval 2026-12-15; Stages 0–7 passed; M4 signed off 2026-12-18.
**Execution authorization:** Stage 7 closeout authorized 2026-12-18; project-owner M4 phase sign-off recorded 2026-12-18.
