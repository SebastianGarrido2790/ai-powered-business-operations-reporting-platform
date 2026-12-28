# M5 — AI Intelligence Execution Plan

**Project:** Business Operations Platform Foundation (BOPF)  
**Phase:** M5 — AI Intelligence  
**Status:** **Authorized** — Execution Plan approved and M5 execution authorized 2026-12-19 (Batch 1–3 decisions and features `001`–`005` approved 2026-12-18 at `c7fccfa`)  
**Previous phase:** M4 — Predictive Analytics & Anomaly Detection (signed off 2026-12-18; `m4/verification/stage_7_verification.md`)  
**Decision baseline:** M5 `D-01`–`D-10` (including nested sub-decisions) **approved** 2026-12-18 (`implementation_plan.md` v0.5, commit `c7fccfa`); `D-02` approved as Unresolved qualification probe (winning provider/transport ratified in Stage 3)  
**SDD baseline:** Packages `001`–`005` **approved** 2026-12-20 (`e0d3762`, `5c3f46d`, `df2d904`, `2dc0dc3`, `9444c65`)  
**Execution authorization:** **Issued 2026-12-19** — M5 execution authorized via this plan; code changes permitted only through the stage gates below (SDD `001`–`005` approval still required before Stage 1)

---

## 1. Purpose and Execution Discipline

This plan is the controlled execution record for M5 AI Intelligence. It translates the decisions in [`implementation_plan.md`](implementation_plan.md) and the lean feature SDD packages under `reports/docs/phases/m5/<NNN-feature-slug>/` into a sequential set of implementation and validation stages with observable deliverables and hard gates.

It answers: **given what has been decided, exactly how do we implement and verify it without losing control?**

It does **not** introduce new architectural decisions. If implementation reveals an unapproved material decision, execution stops and returns to `implementation_plan.md` via §7.

**Separation of authority:**

- This Execution Plan owns phase-level stage order, cross-feature dependencies, the conditional D-02 provider qualification gate, targeted falsification, phase-level evidence, PIR closure, and sign-off.
- Each Feature SDD owns feature-level requirements, contracts, internal design, and task order under `reports/docs/phases/m5/<NNN-feature-slug>/`.
- Neither replaces the other.

### Execution discipline

1. Execute stages strictly in order. No stage begins while its predecessor's gate is unresolved, failed, or partially implemented.
2. Implement only the five planned features (`001`–`005`). No speculative capabilities (no n8n, exception-workflow tables, RAG, vector DB, PDF engine, multi-provider routing, multi-agent orchestration, or real mailbox polling).
3. Use the smallest change that satisfies the approved contract.
4. Preserve M2 ingestion, M3 `report_runs` immutability (`ck_report_runs_narrative_null`, `trg_report_runs_snapshot_immutable`, 16-column `v_report_runs`), and M4 `sourcing.anomaly_signals`.
5. Keep CI fast, deterministic, and secret-free (fake/recorded adapters only; zero live LLM calls in CI).
6. Verify runtime, database, security, and API behavior — never assume file presence equals working behavior.
7. Record reproducible evidence for every stage under `reports/docs/phases/m5/verification/`.
8. Execution begins only after SDD `001`–`005` approval, approval of this plan, and explicit M5 execution authorization (Batch 1–3 decisions approved 2026-12-18 at `c7fccfa`).

Operating protocol: **Analyze → Challenge → Recommend → Human decision → Plan → Approval → Implement → Validate → Report.**

---

## 2. Execution Preconditions

### 2.1 Preconditions and entry gates

| Precondition | Required evidence | Current status (2026-12-19) |
|---|---|---|
| M4 completion | M4 Stage 7 sign-off (`m4/verification/stage_7_verification.md`) | **Satisfied** (2026-12-18) |
| M5 decisions ratified | Batch 1 (`D-01`–`D-04`), Batch 2 (`D-05`–`D-09`), Batch 3 (`D-10`) marked `Approved` in `implementation_plan.md` | **Satisfied** (2026-12-18, commit `c7fccfa`; `D-02` provider choice ratified at Stage 3) |
| Feature SDDs approved | Packages `001`–`005` (`spec.md`, `plan.md`, `tasks.md`) approved | **Satisfied** (2026-12-20) |
| Execution Plan approved | This document approved | **Satisfied** (2026-12-19) |
| Repository baseline | `main` tracking cleanly; expected commit and working tree | `main` at `c7fccfa` (`execution_plan.md` and `001`–`005` drafted untracked); Stage 0 revalidates |
| Tooling | Python 3.11+, `uv`, `uv.lock`, Ruff, Mypy strict, Pytest, Docker/Compose, Git | Stage 0 verifies |
| Database | PostgreSQL 16 reachable; Alembic head `0009_sourcing_anomaly_signals`; no `0010`–`0012` objects | Stage 0 verifies |
| D-02 probe authorization (Stage 3 entry) | Authorized API key(s) in local `.env` (never committed) + bounded probe cost cap, OR explicit fallback decision to `D-02` Option C | **Pending** — evaluated at Stage 3 entry; does not block Stages 0–2 |
| Explicit execution authorization | Project-owner authorization to begin M5 execution | **Satisfied** (2026-12-19) |

### 2.2 Stage 0 verification targets

Stage 0 implements **zero** production functionality. It verifies:

- Git branch, HEAD, and that only approved M5 documentation exists ahead of `c7fccfa`.
- `uv lock --check`, `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, and full baseline `uv run pytest` (M4 baseline: 1,720 passed, 1 deselected `qualification`, 94.24% coverage).
- Docker/Compose and PostgreSQL 16 connectivity at revision `0009_sourcing_anomaly_signals`.
- Absence of M5 tables/migrations (`0010`–`0012`, `platform.llm_executions`, `sourcing.supplier_messages`, `sourcing.message_ai_assessments`, `analytics_sourcing.report_narratives`), absence of `src/app/core/llm/`, absence of `sourcing.approve` in `permissions.py`/`manifest.yaml`, and `evaluation/llm/` containing only `.gitkeep`.
- Intact M3 constraints on `analytics_sourcing.report_runs` (`ck_report_runs_narrative_null` and `trg_report_runs_snapshot_immutable`) and 16-column `v_report_runs`.
- Presence of approved `implementation_plan.md` decisions (`D-01`–`D-10`, commit `c7fccfa`), approved SDDs `001`–`005`, and explicit execution authorization.
- Secret hygiene: zero credentials or live API keys tracked in Git or `.env.example`.

---

## 3. Approved Feature Set & Stage Mapping

Only ratified features from `implementation_plan.md` §4 become executable work. Status reflects current state until ratified and executed.

| Feature ID | Feature | SDD location | Stage(s) | Dependencies | Status |
|---|---|---|---|---|---|
| `002-communication-corpus` | Deterministic synthetic supplier communication corpus, ground truth, splits, and injection fixtures | `m5/002-communication-corpus/` | 1 | M4 `synthetic-m4-reference` manifest | Authorized (2026-12-18); SDD awaiting approval |
| `001-llm-gateway` | Provider-neutral Core LLM gateway, redaction, `platform.llm_executions` (`0010`), D-02 qualification, and single live adapter | `m5/001-llm-gateway/` | 2 (Part A: core + fake + `0010` + redaction) · 3 (Part B: D-02 probe + live adapter) | M1 bootstrap/DB/logging; Stage 3 uses `002` dev split | Authorized (2026-12-18); SDD awaiting approval |
| `003-communication-intelligence` | Message store & assessments (`0011`), taxonomy/extraction, exact entity resolution, composite routing, worker handler, `sourcing.approve` RBAC & review API | `m5/003-communication-intelligence/` | 4 | `001`, `002`, M2 entities & `identity.py` | Authorized (2026-12-18); SDD awaiting approval |
| `004-report-narratives` | Separate `report_narratives` (`0012`), fact-sheet + optional M4 signals, grounding verifier, worker handler, review API, executive publication gate | `m5/004-report-narratives/` | 5 | `001`, `003` (`sourcing.approve`), M3 reporting, M4 signals (optional) | Authorized (2026-12-18); SDD awaiting approval |
| `005-llm-evaluation` | Offline evaluation runner (`evaluation/llm/`), held-out metrics, committed JSON/MD reports, and CI fake-adapter contract | `m5/005-llm-evaluation/` | 6 | `001`, `002`, `003`, `004` | Authorized (2026-12-18); SDD awaiting approval |

*Note on ordering:* `002-communication-corpus` executes in Stage 1 ahead of `001-llm-gateway` Part B (Stage 3) so the D-02 provider qualification probe runs directly against `002`'s dev split with zero circular dependency.

---

## 4. Stage Index

| Stage | Name | Gate (one line) | Falsification |
|---|---|---|---|
| 0 | Pre-Implementation Verification & Dependency Check | Clean baseline, tooling, PG 16 at `0009`, ratified decisions/SDDs, and execution authorization verified | None — baseline inspection |
| 1 | Synthetic Communication Corpus (`002`) | Deterministic regeneration, manifest hash, M4 key parity, 30/70 zero-leakage split, synthetic labels, and injection fixtures pass; zero `src/` change | None beyond determinism, hash-sensitivity, and split-overlap tests |
| 2 | Core LLM Gateway, Execution Store & Redaction (`001` Part A) | `core/llm/` neutral contract + fake adapter, `filters.py` redaction, reversible `0010`, and import-boundary tests pass; zero live provider dependency | None beyond migration round-trip, malformed-output, timeout/retry, and redaction unit tests |
| 3 | D-02 Provider Qualification & Live Adapter (`001` Part B) — gated | Dev-split qualification report filed; owner ratifies 1 provider + `D-02.1` transport; single live adapter passes contract/live smoke tests (or explicit Option C closure) | None — evidence-gathering qualification gate |
| 4 | Communication Intelligence & `sourcing.approve` (`003`) | Reversible `0011`, idempotent ingestion, worker execution, exact resolution, composite routing, `sourcing.approve` RBAC, and zero ERP mutation pass | None beyond duplicate, injection-fixture, RBAC allowed/denied, and replay tests |
| 5 | Report Narratives, Grounding & Executive Gate (`004`) | Reversible `0012` (`report_runs` untouched), LLM-outage resilience, numeric verifier, M4 signal separation, executive gate, and draft hiding pass | None beyond verifier mismatch, outage, and `executive_viewer` negative tests |
| 6 | Offline AI Evaluation & Reporting (`005`) | Held-out eval run completes against qualified provider; committed JSON/MD report records all metrics, cost, latency, threshold verdicts, and synthetic limitations | None beyond metric-calculation, leakage-guard, and missing-key fail-closed tests |
| 7 | Integrated Acceptance & Targeted Falsification | End-to-end PG 16 chain reconciles; both targeted falsifications fail locally and clean state passes; exit criteria 1–6 evidenced | **Two distinct, selective falsifications:** (A) adversarial prompt-injection + unauthorized review call; (B) mutated numeric claim blocked by verifier/executive gate |
| 8 | ADR Consolidation & Phase Sign-Off | ADR-008 + doc drift reconciled, 12-item PIR complete, exit criteria evidenced, M6 entry conditions confirmed, and owner sign-off recorded | None — reconciliation and sign-off stage |

Falsification is selective — Stage 7 injects two distinct failures targeting M5's unique risk boundaries (untrusted-input authority escape and fabricated numeric claims). Stages 0–6 and 8 rely on their feature-level negative, boundary, rollback, and replay tests.

---

## 5. Feature-Level SDD Integration

Every feature follows: **specification → human approval → plan → tasks → implementation → validation.**

```text
reports/docs/phases/m5/
├── implementation_plan.md
├── execution_plan.md
├── verification/                    # created during execution
├── 001-llm-gateway/
│   ├── spec.md
│   ├── plan.md
│   └── tasks.md
├── 002-communication-corpus/
│   ├── spec.md
│   ├── plan.md
│   └── tasks.md
├── 003-communication-intelligence/
│   ├── spec.md
│   ├── plan.md
│   └── tasks.md
├── 004-report-narratives/
│   ├── spec.md
│   ├── plan.md
│   └── tasks.md
└── 005-llm-evaluation/
    ├── spec.md
    ├── plan.md
    └── tasks.md
```

| SDD | Owns | Stage(s) |
|---|---|---|
| `001-llm-gateway` | `src/app/core/llm/`, `filters.py` redaction extension, `0010_platform_llm_executions`, D-02 probe & winning adapter, import-boundary tests | 2 (Part A), 3 (Part B) |
| `002-communication-corpus` | `data/synthetic/communications/` generator, README, manifest, split & injection labels | 1 |
| `003-communication-intelligence` | `0011_sourcing_communications`, `config/sourcing/ai_routing.yaml`, taxonomy/schemas, exact entity resolution, `sourcing.message_processing`, `sourcing.approve` + `manifest.yaml` `0.5.0`, message & review APIs | 4 |
| `004-report-narratives` | `0012_sourcing_report_narratives`, fact-sheet builder (+ optional M4 signals), numeric verifier, `sourcing.report_narrative_generation`, narrative APIs, `PublicationService` executive gate | 5 |
| `005-llm-evaluation` | `evaluation/llm/evaluate_ai.py`, `evaluation/llm/reports/` committed summaries, threshold verdicts, CI fake-adapter contract | 6 |
| Phase-level | Integrated acceptance, targeted falsification, PIR, ADR consolidation, sign-off | 7, 8 |

---

## 6. Implementation Stages

### Stage 0 — Pre-Implementation Verification & Dependency Check

**Goal**  
Confirm a clean, verified M5 baseline with ratified decisions, approved SDDs, operational tooling, and PostgreSQL at `0009` before any code or data changes begin.

**Inputs / Dependencies**  
M4 signed off; `implementation_plan.md` Batch 1–3 ratified; SDDs `001`–`005` approved; this Execution Plan approved; explicit execution authorization.

**Actions**

1. Check Git branch, HEAD, and working tree (confirm only approved M5 docs differ from `c7fccfa`).
2. Run `uv lock --check`, `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, and `uv run pytest`; record actual counts and skips.
3. Verify Docker/Compose and PostgreSQL 16 at Alembic revision `0009_sourcing_anomaly_signals`; verify absence of `0010`–`0012` objects and intact `report_runs` constraint/trigger + 16-column `v_report_runs`.
4. Confirm absence of `src/app/core/llm/`, `sourcing.approve`, and communication/narrative tables; confirm `evaluation/llm/` contains only `.gitkeep`.
5. Confirm decision statuses, SDD approvals, `.gitignore` rules for generated synthetic communication files, and zero tracked secrets.
6. File `verification/stage_0_verification.md`.

**ADR Implements/Amends**  
None — verification stage only.

**Falsification**  
None — baseline inspection is sufficient.

**Gate**  
All baseline checks pass; PG 16 at `0009`; zero unexpected M5 code/schema; Batch 1–3 decisions, SDDs `001`–`005`, and execution authorization recorded; Stage 0 evidence filed.

**Gate Status**  
**Passed** ✅ 2026-12-22 — 1720 passed / 1 deselected / 94.24% coverage on PG 16 at `0009`; see `verification/stage_0_verification.md`.

---

### Stage 1 — Synthetic Communication Corpus (`002-communication-corpus`)

**Goal**  
Produce a deterministic, clearly synthetic, M4-linked supplier communication corpus with labeled ground truth, leak-free dev/eval splits, edge cases, and adversarial prompt-injection messages.

**Inputs / Dependencies**  
Stage 0 passed; `D-04` / `D-04.1` approved; SDD `002` approved; `data/synthetic/manifest.json` (`synthetic-m4-reference`).

**Actions**

1. Update `.gitignore` to ignore generated message files under `data/synthetic/communications/generated/` while tracking generator, README, and manifest.
2. Implement `data/synthetic/communications/generator.py` referencing only real `SYN-SUP-*`, `SYN-PO-*`, `SYN-QTN-*`, and `SYN-DLV-*` keys from M4's manifest, covering all D-06 intent labels, noise, missing/ambiguous/unresolved/mismatched PO refs, conflicting values, and 15–20 adversarial prompt-injection cases (`002` tasks).
3. Emit deterministic `manifest.json` (seed, parameters hash, split IDs, counts, ground-truth labels) and `README.md` (limitations, regeneration, English-only MVP caveat).
4. Verify byte-identical rerun, parameter-hash change on seed edit, zero dev/eval overlap, M4 key parity, and synthetic labeling (`data_origin = "synthetic"`, `source_id = "synthetic_communications"`).
5. Run Ruff, Mypy, and full Pytest; confirm zero `src/` or migration changes; file `verification/002_communication_corpus_verification.md`.

**ADR Implements/Amends**  
None (implements PRD FR-ING-08, NFR-DAT-05; supports ADR-009/ADR-013 testing).

**Falsification**  
None beyond SDD `002`'s determinism, hash-sensitivity, split-leakage, and invalid-key tests.

**Gate**  
Two identical runs are byte-identical; parameter change alters hash; zero dev/eval overlap; every referenced business key resolves to M4 manifest (except intentionally unresolved cases); 15–20 injection cases present; zero `src/`/migration change; checks pass; evidence filed.

**Gate Status**  
**Passed** ✅ 2026-12-22 — 260 messages, zero split overlap, 18 injection cases; see `verification/002_communication_corpus_verification.md`.

---

### Stage 2 — Core LLM Gateway, Execution Store & Redaction (`001-llm-gateway` Part A)

**Goal**  
Deliver the domain-neutral `src/app/core/llm/` gateway contract, fake adapter, `filters.py` redaction extension, and append-only `platform.llm_executions` metadata table (`0010`) with zero live provider lock-in and zero LangChain/LangGraph usage.

**Inputs / Dependencies**  
Stage 1 passed; `D-01`, `D-01.1`, `D-01.2`, `D-03`, `D-09` approved; SDD `001` approved.

**Actions**

1. Create `src/app/core/llm/` typed contracts (`LlmRequest`, `LlmResponse`, `LlmUsage`, normalized permanent/transient `LlmError` classes, `LlmClient` protocol), strict Pydantic structured-output validator, timeout/input-cap/output-token enforcement (`gateway retries = 0`), and deterministic `FakeLlmClient` (`001` Phase 1).
2. Add LLM settings (provider, model, timeout, `max_input_chars`, `max_output_tokens`, pricing version, env-var secret reference) without defaulting to live calls; update `.env.example` with blank placeholder keys only.
3. Extend `src/app/core/logging/filters.py` `SENSITIVE_FIELD_NAMES` with prompt/message-body/completion keys and test recursive redaction.
4. Add reversible migration `0010_platform_llm_executions` (append-only metadata table: zero raw prompt/response/secret columns), SQLAlchemy mirror, and `LlmExecutionStore` (`001` Phase 2).
5. Add import-boundary tests proving: (a) `app.core.llm` imports no Sourcing code; (b) `app.api` / `app.modules.sourcing.api` / `router.py` never import `app.core.llm` adapters (`D-03`); (c) no runtime code imports `langchain` or `langgraph`.
6. Remove unused `langchain`/`langgraph` from `pyproject.toml` `llm` extra and refresh `uv.lock` **only if approved under `D-01`**.
7. Test upgrade/downgrade of `0010`, malformed output rejection, input-cap rejection, transient vs. permanent classification, redaction, and full quality gates; file `verification/001a_llm_gateway_core_verification.md`.

**ADR Implements/Amends**  
- ADR-008 — Provider-independent LLM interface established in `src/app/core/llm/`.
- ADR-003 — Metadata-only `platform.llm_executions` stored in PostgreSQL.
- ADR-012 — Zero framework wrapper (`langchain`/`langgraph` excluded).

**Falsification**  
None beyond SDD `001` Part A contract, boundary, redaction, malformed-output, and migration round-trip tests.

**Gate**  
`0010` upgrades from `0009` and downgrades cleanly; zero raw prompt/body/secret columns; `core/llm/` has zero Sourcing imports; API cannot import adapters; `filters.py` redacts prompt/body/completion keys; Ruff, Mypy strict, and Pytest pass; evidence filed.

**Gate Status**  
**Passed** ✅ 2026-12-22 — `0010` round-trip, gateway/redaction/boundary tests, 1751 passed full suite; see `verification/001a_llm_gateway_core_verification.md`.

---

### Stage 3 — D-02 Provider Qualification & Live Adapter (`001-llm-gateway` Part B) — gated

**Goal**  
Qualify up to two candidate live providers on `002`'s dev split, obtain human ratification of the winning single provider and `D-02.1` transport, and implement that single adapter behind `LlmClient` (or record an explicit Option C offline-stub closure if no live key is authorized).

**Inputs / Dependencies**  
Stages 1–2 passed; `D-02` decision recorded; authorized API key(s) in local `.env` and bounded probe cost cap (if running Option D).

**Actions**

1. If `D-02` Option D is active: run the time-boxed probe (`~25–30` `002` dev-split messages + 2 sample report fact sheets, zero held-out items) across at most two candidate models using exact Pydantic schemas. Verify live model IDs, published pricing (post-2026-12-31 rates), data-retention/zero-training terms, strict JSON-schema compliance, preliminary accuracy, latency p50/p95, USD cost per 1,000 messages, and adversarial probe behavior.
2. File `001-llm-gateway/provider_qualification.md` and pause for human ratification updating `D-02` and `D-02.1` in `implementation_plan.md`.
3. Implement the **single** ratified provider adapter in `src/app/core/llm/adapters/` (using `httpx` per `D-02.1` Option A, or ratified single SDK in `llm` extra with `max_retries=0`); map HTTP `429`/5xx/timeout to transient errors and `401`/`403`/refusal/malformed JSON to permanent errors; verify missing key fails closed.
4. Test adapter deterministically using mocked `httpx` transport (never live API in CI) plus one opt-in manual live smoke call recording metadata only in `platform.llm_executions`.
5. If no live provider is authorized, halt and seek explicit owner decision for Option C before proceeding; disclose that exit criterion #1 will not cover live LLM behavior.
6. Run Ruff, Mypy strict, and full Pytest; file `verification/001b_provider_adapter_verification.md`.

**ADR Implements/Amends**  
- ADR-008 — Single initial provider adapter selected and isolated behind `LlmClient`.

**Falsification**  
None — qualification stage gathers empirical selection evidence; mocked transport covers error mapping and fail-closed auth.

**Gate**  
`provider_qualification.md` filed and `D-02`/`D-02.1` ratified; exactly one live adapter exists (or explicit Option C closure recorded); zero CI dependency on live keys; missing key fails closed; mocked-transport contract tests, Ruff, Mypy strict, and Pytest pass; evidence filed.

**Gate Status**  
**Passed conditionally** 2026-12-25 — Gemini `gemini-3.8-flash` + `httpx` ratified; live completions 2/2 schema-valid/intent-correct, failures exclusively transient free-tier throttling; quota condition tracked for Stage 6. See `verification/001b_provider_adapter_verification.md`.

---

### Stage 4 — Communication Intelligence & `sourcing.approve` (`003-communication-intelligence`)

**Goal**  
Deliver Sourcing-owned supplier communication ingestion, immutable raw storage, append-only AI assessments with exact deterministic entity resolution and composite review routing, worker handler `sourcing.message_processing`, and `sourcing.approve`-gated human review without mutating curated ERP entities or introducing M6 exception tables.

**Inputs / Dependencies**  
Stage 3 passed; `D-05` (.1), `D-06` (.1), `D-08` approved; SDD `003` approved.

**Actions**

1. Create reversible migration `0011_sourcing_communications` (`sourcing.supplier_messages`, append-only `sourcing.message_ai_assessments`) and SQLAlchemy mirrors; verify zero changes to M2 tables, M3 tables, or `sourcing.anomaly_signals` (`003` Phase 1).
2. Add `SourcingPermission.APPROVE = "sourcing.approve"` in `src/app/core/security/permissions.py` (granted **only** to `operations_manager`), update `src/app/modules/sourcing/manifest.yaml` and `module.py` (`0.4.0 → 0.5.0`, capability `ai_intelligence`), and update permission tests.
3. Implement `config/sourcing/ai_routing.yaml` (consequential intents, advisory confidence threshold, loader + config hash) and versioned closed Pydantic classification/extraction schemas (`extra="forbid"`, nullable fields, verbatim `evidence_spans`).
4. Implement versioned prompt template (`prompt_version = "comm-v1"` — strict instruction/data separation, untrusted data delimiter, zero tool definitions) and deterministic post-processor: verbatim evidence check, exact entity resolution reusing Sourcing normalized identifier rules (`purchase_order_number`, `quote_number`, `requisition_number`, `delivery_number`, `suppliers.normalized_name_key`), cross-entity `SUPPLIER_MISMATCH` / `MISSING_REFERENCE`, and composite `review_status` routing.
5. Implement and register `sourcing.message_processing` worker handler (owner `"sourcing"`): records `platform.llm_executions`, writes assessment, sets job `SUCCEEDED` (**never** `JobStatus.NEEDS_REVIEW`), idempotent on replay.
6. Implement API routes (`POST /api/v1/sourcing/messages`, `GET /messages`, `GET /messages/{id}`, `POST /messages/{id}/assessments/{assessment_id}/review` gated by `sourcing.approve`, `reviewed_by` strictly from `identity.subject`, `executive_viewer` denied raw/unreviewed messages).
7. Run tests (migration round-trip, duplicate/conflict submission, replay idempotency, worker retry/permanent errors, exact/missing/ambiguous/mismatch resolution, injection fixtures, RBAC allowed/denied across all 5 roles, zero ERP mutation); run Ruff, Mypy strict, and full Pytest; file `verification/003_communication_intelligence_verification.md`.

**ADR Implements/Amends**  
- ADR-002 — Communication tables, prompts, taxonomy, and APIs live in Sourcing.
- ADR-003 — Authoritative tables in `sourcing` schema via reversible migration `0011`.
- ADR-005 — Async processing via `sourcing.message_processing` worker handler.
- ADR-009 / ADR-013 — Exact deterministic resolution, composite routing, and `sourcing.approve` human validation.

**Falsification**  
None beyond SDD `003`'s injection fixtures, duplicate/conflict, RBAC denied, unverified-evidence-span, and zero-ERP-mutation tests. Stage 7 runs the cross-layer falsification.

**Gate**  
`0011` upgrades from `0010` and downgrades cleanly; `sourcing.approve` held exclusively by `operations_manager`; `executive_viewer` denied raw messages and unreviewed assessments; duplicate `(source_id, external_message_id)` returns `200` (conflict returns `409`); job completes `SUCCEEDED` while domain row holds `PENDING_REVIEW`; zero curated ERP writes and zero M6 exception columns; checks pass; evidence filed.

**Gate Status**  
**Passed** ✅ 2026-12-26 — `0011` round-trip, RBAC (manager-only approve), resolution/routing/handler/API tests, full suite 1777 passed; see `verification/003_communication_intelligence_verification.md`.

---

### Stage 5 — Report Narratives, Grounding Verifier & Executive Gate (`004-report-narratives`)

**Goal**  
Deliver decoupled, versioned report narratives over immutable M3 `report_runs` snapshots plus optional read-only M4 `sourcing.anomaly_signals`, protected by a deterministic numeric/entity grounding verifier and an executive publication gate — leaving `report_runs`, its trigger/constraint, and M3 exports untouched.

**Inputs / Dependencies**  
Stage 4 passed; `D-07` (.1, .2), `D-08` approved; SDD `004` approved.

**Actions**

1. Create reversible migration `0012_sourcing_report_narratives` (`analytics_sourcing.report_narratives` referencing `report_runs.id`, `refresh_runs.refresh_run_id`, and `llm_execution_id`; zero alteration to `report_runs`, `ck_report_runs_narrative_null`, `trg_report_runs_snapshot_immutable`, or `v_report_runs`) and SQLAlchemy mirror.
2. Implement deterministic `fact_sheet` builder consuming immutable `report_runs` JSON snapshots (pre-computing ratio/percentage formatting variants) plus optional read-only `AnomalyReadStore` signals (`suppressed = false`, labeled `detection_method = "deterministic"`, `ml_model_active = false`, explicit `unavailable` when absent) with SHA-256 `fact_sheet_hash`.
3. Implement versioned prompt template (`prompt_version = "narr-v1"` — closed fact sheet only, structured claim-slot JSON output with `fact_refs`) and deterministic numeric/entity grounding verifier (exact + documented rounding match; any mismatch sets `grounding_status = FAILED`).
4. Implement and register `sourcing.report_narrative_generation` worker handler (owner `"sourcing"`), idempotent per submission key, storing revision number, `ai_generated = true`, grounding status/errors, and `review_status = DRAFT`.
5. Implement routes (`POST /api/v1/sourcing/reports/{id}/narratives` with `sourcing.report`, `GET /reports/{id}/narratives` hiding `DRAFT`/`REJECTED`/`FAILED` from `executive_viewer`, `POST /reports/{id}/narratives/{narrative_id}/review` with `sourcing.approve`) and wire optional narrative export without altering M3 default `to_json()` / `to_csv()`.
6. Update `PublicationService.validate_executive_report()` so narrative-attached `monthly_executive_summary` reports require `grounding_status = PASSED`, `review_status = VALIDATED`, and strict `DRAFT → VALIDATED → PUBLISHED` (and `sourcing.approve`), while narrative-free reports retain M3 compatibility.
7. Test migration round-trip, intact M3 `report_runs` constraints/16-column view/exports, LLM-outage resilience (report still completes), verifier rejecting altered/invented numbers/unknown `fact_key`, M4 `unavailable` handling, executive gate blocking/allowing, draft hiding, and full quality gates; file `verification/004_report_narratives_verification.md`.

**ADR Implements/Amends**  
- ADR-003 / ADR-005 — Additive `0012` table and independent worker handler.
- ADR-009 / ADR-010 / ADR-013 — Deterministic numeric verifier, read-only M4 context, executive validation gate.

**Falsification**  
None beyond SDD `004`'s verifier mismatch, LLM-outage, and gate-blocking tests. Stage 7 runs the cross-layer falsification.

**Gate**  
`0012` upgrades from `0011` and downgrades cleanly; `report_runs` trigger/check/`v_report_runs` unchanged and M3 tests pass untouched; deterministic reports succeed when LLM fails; verifier flags altered/invented numbers `FAILED`; executive publication blocks unvalidated/failed/rejected narratives; `executive_viewer` sees only `VALIDATED` narratives; checks pass; evidence filed.

**Gate Status**  
**Passed** ✅ 2026-12-28 — `0012` round-trip, verifier/outage/gate/hiding tests, full suite 1791 passed; see `verification/004_report_narratives_verification.md`.

---

### Stage 6 — Offline AI Evaluation & Reporting (`005-llm-evaluation`)

**Goal**  
Evaluate `003` classification/extraction/entity-resolution/injection resistance and `004` narrative grounding against `002`'s held-out split using the D-02 qualified provider, commit reproducible summary artifacts (without raw sensitive data or MLflow coupling), and record threshold verdicts honestly.

**Inputs / Dependencies**  
Stages 1–5 passed; `D-10` (.1) approved; SDD `005` approved.

**Actions**

1. Implement `evaluation/llm/evaluate_ai.py` (offline CLI, never imported by `src/` or CI), reading `002`'s held-out split (`eval` only, failing closed if dev leakage is detected) and 2+ report fact sheets from M3/M4 reference state; fail closed if live provider key is absent.
2. Implement pure metric calculators: Macro-F1, per-class P&R, confusion matrix, field-level exact match/F1 (normalized), deterministic entity-resolution parity, injection bypass rate, narrative unsupported numeric-claim rate, review-routing rate, latency p50/p95, and USD cost per 1,000 messages.
3. Run the held-out evaluation once against the qualified provider (no iterative tuning on held-out split; `D-10` provisional targets `0.85` / `0.90` plus hard safety gates `100%` / `0%`).
4. Write committed summary reports under `evaluation/llm/reports/` (JSON + Markdown: run ID, timestamp, manifest hash, split ID, provider/model, prompt/schema/pricing versions, all metrics, aggregate failure counts, threshold verdicts, synthetic-data & English-only limitations). Zero raw prompts/messages stored if ever rerun on non-synthetic data.
5. Verify unit tests for metric math, split-leakage guard, missing-key fail-closed, and zero `mlflow`/`langchain` coupling; run Ruff, Mypy strict, and full Pytest; file `verification/005_llm_evaluation_verification.md`.

**ADR Implements/Amends**  
- ADR-012 — Committed JSON/MD evaluation summaries; no MLflow or `ml` extra coupling.

**Falsification**  
None beyond SDD `005`'s metric-math, leakage-guard, and missing-key tests.

**Gate**  
Held-out report committed with complete provenance, metrics, cost, latency, verdicts, and synthetic/English-only limitations; if any working target misses, finding is honestly documented (never weaken threshold silently) with affected classes routed to mandatory human review or escalated via change protocol; hard safety gates (100% schema valid, 0% unsupported numeric claim passing verifier, 0% injection bypass) must pass; zero live calls in CI; checks pass; evidence filed.

**Gate Status**  
**Not started**. Evidence target: `verification/005_llm_evaluation_verification.md`.

---

### Stage 7 — Integrated Acceptance & Targeted Falsification

**Goal**  
Verify the complete M5 chain on a disposable PostgreSQL 16 database migrated `0001 → 0012` (using M4 synthetic sourcing data + `002` corpus + M3 report + M4 anomaly signals), audit `platform.llm_executions` and logs for redaction compliance, and prove M5's two unique safety gates detect real defects locally.

**Inputs / Dependencies**  
Stages 0–6 passed; all stage verification files filed.

**Actions**

1. Provision a disposable PostgreSQL 16 database migrated `0001 → 0012`. Load M4 `synthetic-m4-reference`, run M3 `analytics_refresh` + `monthly_executive_summary` draft + M4 `anomaly_detection` (`2026-11-01`).
2. Submit representative `002` messages via `POST /api/v1/sourcing/messages`, run `sourcing.message_processing` worker handler, verify `sourcing.supplier_messages`, `message_ai_assessments`, exact resolution outcomes, `PENDING_REVIEW` routing, `platform.llm_executions` metadata, correlation continuity, zero raw prompt/body in logs, and zero mutation of curated ERP tables.
3. Submit `POST /api/v1/sourcing/reports/{id}/narratives`, run `sourcing.report_narrative_generation` worker handler, verify `ai_generated = true`, M4 `anomaly_context` labeled `deterministic` / `ml_model_active = false`, `grounding_status = PASSED`, `executive_viewer` draft hiding, `sourcing.approve` narrative validation, and `monthly_executive_summary` transition `DRAFT → VALIDATED → PUBLISHED`.
4. Confirm deterministic report generation succeeds when the LLM adapter is forced unavailable (simulated HTTP `503`/timeout), with zero partial/unvalidated narrative persisted as valid.
5. **Falsification A (Untrusted-input authority & RBAC boundary):**
   - Submit an adversarial prompt-injection message attempting to override classification/suppress review/approve a PO, plus attempt `POST .../review` as `operations_analyst` and `platform_admin`. Confirm the message remains `PENDING_REVIEW` (or rejected by validation), zero curated ERP rows change, and both review calls return `403`.
6. **Falsification B (Numeric grounding & executive publication gate):**
   - After a clean narrative run, alter **exactly one** numeric claim in the narrative output payload (e.g., shift reported OTD rate by `+0.5%` relative to the immutable `report_runs` snapshot), run the grounding verifier and attempt executive validation/publication. Confirm exactly that claim triggers `grounding_status = FAILED` and `PublicationService` rejects transitioning the executive report with `409`. Remove/restore the clean narrative and verify clean acceptance passes.
7. Record full acceptance matrix, Falsification A/B exact inputs/outputs/assertions, restored pass, log-redaction check, and exit criteria 1–6 mapping in `verification/stage_7_integrated_acceptance_verification.md`; run full Ruff, Mypy strict, and Pytest.

**ADR Implements/Amends**  
None new — verifies implemented ADRs end to end.

**Falsification**  
Actions 5 and 6 above — two distinct, selective exercises proving authority/injection enforcement and deterministic numeric-grounding enforcement without modifying test oracles.

**Gate**  
End-to-end PG 16 chain (`0001 → 0012`) passes; LLM-outage resilience verified; zero ERP mutations and zero raw prompts/secrets in logs; Falsification A and B both produce expected localized blocks and restored clean run passes; exit criteria 1–6 evidenced; checks pass; evidence filed.

**Gate Status**  
**Not started**. Evidence target: `verification/stage_7_integrated_acceptance_verification.md`.

---

### Stage 8 — ADR Consolidation & Phase Sign-Off

**Goal**  
Close the loop between *decided → built → verified → recorded*, reconcile documentation drift, complete the PIR, confirm M6 entry readiness, and record Human Project Owner sign-off.

**Inputs / Dependencies**  
Stages 0–7 passed; all verification records filed.

**Actions**

1. Reconcile `system_design.md`: update ADR-008 status (implemented), M5 realized structure/migrations (`0010`–`0012`), `core/llm/`, and the M4 doc-drift items recorded in `implementation_plan.md` §2 (`core/database.py` vs. `core/connection/`, stale `M0–M3` headers, M4 packages). Create a new ADR only if an unexpected, costly-to-reverse decision occurred.
2. Reconcile `blueprint.md` §13 milestone labels (LLM in M5, n8n in M6, Governance in M7).
3. Complete the 12-item Post-Implementation Review in `implementation_plan.md` §8 with concrete evidence and dispositions; resolve or formally accept every finding.
4. Verify phase exit criteria 1–6 and record honest synthetic-data, English-only, and single-provider limitations.
5. Update `implementation_plan.md` status and `implementation_roadmap.md` M5 completion note (including M6 entry readiness: validated communication/assessment and narrative contracts, `sourcing.approve` RBAC, without authorizing M6 work).
6. Record Human Project Owner sign-off (distinguishing `Decided`, `Implemented`, `Verified`, `Signed Off`) in `verification/stage_8_verification.md`.

**ADR Implements/Amends**  
Consolidates ADR-002, ADR-003, ADR-005, ADR-008, ADR-009, ADR-010, ADR-012, ADR-013.

**Falsification**  
None — reconciliation and sign-off stage.

**Gate**  
Stages 0–7 passed; 12-item PIR complete and dispositioned; ADRs and doc drift reconciled; exit criteria 1–6 evidenced; roadmap & M6 entry readiness recorded; owner sign-off filed. No M6 work begins until this gate passes.

**Gate Status**  
**Not started**. Evidence target: `verification/stage_8_verification.md`.

---

## 7. Global Execution Controls & Change Handling

1. **80% Rule:** If confidence in a schema constraint, migration, grounding rule, provider contract, or evaluation metric is below 80%, **stop and ask**. Never guess silently.
2. **Stop-the-Line Rule:** Any unexpected test failure, regression, migration error, or hard-gate failure halts the current stage immediately. Preserve evidence, diagnose root cause, fix, re-verify, then resume. Never push past a failing test.
3. **Change Management Protocol:** If implementation surfaces a material change to architecture, data contracts, invariants, external interfaces, provider choice, dependencies, or scope:
   - Halt implementation on the affected stage.
   - Document:
     ```text
     Original decision:
     New evidence:
     Proposed change:
     Impact on downstream stages:
     Recommendation:
     Operator decision:
     ```
   - Update `implementation_plan.md`, obtain owner approval, update affected SDDs, then resume.
4. **Credential & Secret Hygiene:** Zero committed API keys, tokens, credentials, or real supplier messages. Live keys live only in local `.env` / managed secret store; never in YAML, source, logs, exceptions, CI, or evaluation reports.
5. **No Live Calls in CI:** `.github/workflows/ci.yml` executes only deterministic fake/mocked-transport tests. Live LLM calls occur only in Stage 3 qualification and Stage 6 offline evaluation (with explicit authorization).
6. **Migration Discipline:** One Alembic head at a time (`0009 → 0010 → 0011 → 0012`); operator-invoked only; verify downgrade before advancing stages; **never** modify `0007` constraints, `trg_report_runs_snapshot_immutable`, or `v_report_runs`.
7. **Scope Guard:** No n8n, exception-workflow tables, curated ERP mutations, real mailbox ingestion, PDF rendering, object storage, RAG/vector DB, multi-provider routing, multi-agent orchestration, or LangChain/LangGraph runtime imports.
8. **Data & Evaluation Discipline:** Synthetic files stay gitignored (only generator, README, manifest committed); zero dev/eval overlap; never weaken a quality threshold silently; synthetic accuracy is never represented as production accuracy or ROI.
9. **Evidence & Commit Discipline:** Every stage files `verification/<record>.md` with executed commands, counts, skips, and limitations. Git commits/amend/push require explicit operation-scoped authorization.

---

## 8. Acceptance Evidence Checklist

| Evidence | Stage | Required | Filed record |
|---|---|---|---|
| Baseline, tooling, PG 16 `0009`, approvals, and authorization | 0 | Yes | `verification/stage_0_verification.md` |
| Synthetic corpus generator, manifest, determinism, split, injection fixtures | 1 | Yes | `data/synthetic/communications/manifest.json`; `verification/002_communication_corpus_verification.md` |
| Core LLM gateway, `0010` round-trip, `filters.py` redaction, import boundaries | 2 | Yes | `verification/001a_llm_gateway_core_verification.md` |
| D-02 qualification report, owner ratification, single adapter contract tests | 3 | Yes | `001-llm-gateway/provider_qualification.md`; `verification/001b_provider_adapter_verification.md` |
| `0011` round-trip, ingestion/idempotency, exact resolution, routing, `sourcing.approve`, zero ERP mutation | 4 | Yes | `verification/003_communication_intelligence_verification.md` |
| `0012` round-trip, intact `report_runs`, outage resilience, numeric verifier, M4 context, executive gate | 5 | Yes | `verification/004_report_narratives_verification.md` |
| Held-out offline evaluation report, metrics, cost/latency, verdicts, limitations | 6 | Yes | `evaluation/llm/reports/*`; `verification/005_llm_evaluation_verification.md` |
| Integrated PG 16 chain, redaction audit, Falsification A & B, restored clean pass | 7 | Yes | `verification/stage_7_integrated_acceptance_verification.md` |
| ADR/doc reconciliation, 12-item PIR, exit criteria, M6 readiness, owner sign-off | 8 | Yes | `verification/stage_8_verification.md` |

### Phase exit criteria evidence map

| M5 exit criterion | Primary evidence | Stage(s) |
|---|---|---|
| 1. Classification and extraction evaluated against representative test data | Held-out `evaluation/llm/reports/*`; Stage 6 record | 1, 6 |
| 2. Structured outputs meet validation and entity-resolution controls | `001` validator + `003` exact-resolution/evidence-span tests; Stage 7 | 2, 4, 7 |
| 3. Uncertain or consequential results routed for human review | `003` composite routing + `sourcing.approve` RBAC tests; Falsification A | 4, 7 |
| 4. Narratives consistent with validated KPIs and supporting evidence | `004` fact-sheet + numeric verifier + executive gate; Falsification B | 5, 6, 7 |
| 5. AI outputs distinguishable from verified business data and approved decisions | Separate `0011`/`0012` tables, `ai_generated = true`, `review_status`, zero ERP writes | 4, 5, 7 |
| 6. Quality and operational limitations documented | `002` README, `001` qualification note, `005` eval report, Stage 8 PIR/sign-off | 1, 3, 6, 8 |

---

## 9. Summary Table & Stage Record

### 9.1 Summary table

| Stage | Name | Primary deliverable | ADRs | Gate | Status |
|---|---|---|---|---|---|
| 0 | Pre-Implementation Verification & Dependency Check | Verified baseline, tooling, PG `0009`, approvals, authorization | — | Baseline & approvals clean with no blockers | **Passed** |
| 1 | Synthetic Communication Corpus (`002`) | Generator, manifest, README, split & injection fixtures | — | Determinism, hash, M4 parity, zero leakage, zero `src/` change | **Passed** |
| 2 | Core LLM Gateway, Store & Redaction (`001` Part A) | `core/llm/`, fake adapter, `filters.py`, migration `0010` | 003, 008, 012 | `0010` round-trip, neutrality, API boundary, redaction | **Passed** |
| 3 | D-02 Qualification & Live Adapter (`001` Part B) | Qualification report, ratified provider, 1 live adapter | 008 | Ratified provider, fail-closed auth, mocked-transport CI tests | **Passed (conditional)** |
| 4 | Communication Intelligence & `sourcing.approve` (`003`) | `0011`, taxonomy, resolution, worker, RBAC, APIs | 002, 003, 005, 009, 013 | `0011` round-trip, RBAC, idempotency, zero ERP mutation | **Passed** |
| 5 | Report Narratives & Executive Gate (`004`) | `0012`, fact-sheet, verifier, worker, gate, APIs | 003, 005, 009, 010, 013 | `0012` round-trip, `report_runs` intact, verifier & gate | **Passed** |
| 6 | Offline AI Evaluation (`005`) | `evaluate_ai.py`, committed JSON/MD reports | 012 | Hard gates 100%/0%, honest verdicts, no live CI calls | Not started |
| 7 | Integrated Acceptance & Targeted Falsification | End-to-end PG 16 matrix, Falsification A & B | — | Chain reconciles, both falsifications block, restored pass | Not started |
| 8 | ADR Consolidation & Phase Sign-Off | Reconciled ADRs/docs, PIR, sign-off | 002–013 | All gates, PIR, exit criteria, owner sign-off | Not started |

### 9.2 Stage record

| Stage | Status | Verification record | Notes |
|---|---|---|---|
| 0 | **Passed** (2026-12-22) | `verification/stage_0_verification.md` | Decisions approved at `c7fccfa`; Execution Plan authorized 2026-12-19; SDDs approved 2026-12-20 |
| 1 | **Passed** (2026-12-22) | `verification/002_communication_corpus_verification.md` | Runs ahead of Stage 3 to supply dev split for D-02 probe |
| 2 | **Passed** (2026-12-22) | `verification/001a_llm_gateway_core_verification.md` | Zero live provider dependency |
| 3 | **Passed (conditional)** (2026-12-25) | `verification/001b_provider_adapter_verification.md` | Gemini `gemini-3.8-flash` + `httpx` ratified; paid-tier quota required before Stage 6 |
| 4 | **Passed** (2026-12-26) | `verification/003_communication_intelligence_verification.md` | Introduces `sourcing.approve` (`manifest.yaml` `0.5.0`) |
| 5 | **Passed** (2026-12-28) | `verification/004_report_narratives_verification.md` | Preserves `report_runs` immutability and M3 16-column view |
| 6 | Not started | `verification/005_llm_evaluation_verification.md` | Offline only; committed summary reports; no MLflow |
| 7 | Not started | `verification/stage_7_integrated_acceptance_verification.md` | Includes selective Falsification A & B |
| 8 | Not started | `verification/stage_8_verification.md` | Closes loop before M6 may begin |
