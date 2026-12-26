# Phase Implementation Plan & Decisions
## M5 — AI Intelligence
### Business Operations Platform Foundation (BOPF) · Sourcing Operations Intelligence

| Property | Value |
|---|---|
| Document type | Phase Implementation Plan & Architectural Decisions |
| Phase | M5 — AI Intelligence |
| Version | 0.5 — Batch 1–3 decisions + all five features approved/authorized |
| Status | **Batch 1–3 approved and all five candidates approved/authorized (2026-12-18) — proceed via SDD/execution-plan stage gates; no implementation outside those gates** |
| Preceding phase | M4 — Predictive Analytics & Anomaly Detection (signed off 2026-12-18) |
| Governing requirements | `reports/docs/implementation_roadmap.md` §3 M5 · `reports/docs/grounding/prd.md` (§3, §4.3, §6.4–§6.8, §7.2, §7.5, §8.1–§8.3, §9, §10.3) · `reports/docs/grounding/product_charter.md` (§6, §8-E, §9, §10) · `reports/docs/grounding/user_story.md` (US-07–09, US-11–15, §13) · `invariants.md` |
| Authoritative ADRs | ADR-001 · ADR-002 · ADR-003 · ADR-005 · ADR-008 · ADR-009 · ADR-010 · ADR-011 · ADR-012 · ADR-013 · ADR-014 (`reports/docs/architecture/system_design.md`) |
| Companion architecture baseline | `reports/docs/architecture/blueprint.md` |
| Phase exit authority | Human Project Owner |

---

## 1. Phase Context

### Objective

Introduce controlled, evaluated, provider-neutral LLM capabilities to classify supplier communications, extract structured fields with deterministic validation and entity resolution, and generate grounded narrative explanations over validated operational reports — while enforcing strict untrusted-input isolation, human review for uncertain or consequential outputs, and clear separation between AI outputs, authoritative data, and approved decisions.

### Applicable requirements, invariants, and ADRs

| Source | IDs / Clause | Relevance to M5 |
|---|---|---|
| Roadmap §3 M5 | Capabilities 1–7 · Exit criteria 1–6 | Bounds M5 scope and completion evidence |
| PRD §3.2–3.4 | MVP-08, MVP-10, MVP-11 · PF-08 · Deferred list | Separates in-scope AI from deferred multi-agent, RAG/vector DB, and autonomous actions |
| PRD §4.3 | `sourcing.read`, `sourcing.manage`, `sourcing.approve`, `platform.admin` | Declares RBAC approval permission boundary |
| PRD §6.4 #6 | Missing or ambiguous PO reference in supplier communication | Links communication entity resolution to exception visibility (without building M6 workflow) |
| PRD §6.5 | FR-AI-01, 02, 08, 09, 10 (`Should`); FR-AI-03–07 (`Must`) | Core classification, extraction, schema validation, entity check, review routing, untrusted input, no autonomous writes, evaluation metrics |
| PRD §6.6 | FR-REP-01–05, 07, 08 (`Must`); FR-REP-06, 09 (`Should`) | Grounded report narrative generation; no invented/altered KPIs; executive validation gate |
| PRD §6.7 | FR-HUM-01–07 (`Must`) | Human review before consequential use, actor/timestamp/evidence persistence, RBAC enforcement, email ≠ approval, ERP authority separation |
| PRD §6.8 | FR-OPS-02–09 | Async worker execution, durable status, idempotency, structured logs, audit, AI metrics |
| PRD §8.1–8.3 | AI applicability, validation pipeline, mandatory human validation | Limits LLM to semantic interpretation; mandates deterministic validation + review |
| PRD §9 | NFR-SEC-01–07 · NFR-REL-01–05 · NFR-PER-01–02 · NFR-OBS-01–06 · NFR-DAT-01, 03–05 | Security, redaction, usage/cost metadata, legal gate on real emails, synthetic-data labeling |
| PRD §10.3 | Classification Macro-F1 / P&R · Extraction exact match / F1 · Report correction rate | Evaluation metric definitions |
| `invariants.md` | INV-001–003, INV-005–006, INV-008–018 | Domain ownership, PostgreSQL authority, async jobs, idempotency, deterministic authority, bounded AI, human authority, untrusted input, traceability, controlled migrations, execution-boundary security, evidence-driven infrastructure, single enterprise |
| `system_design.md` | ADR-008 (provider-independent LLM interface, one initial provider) · ADR-009 · ADR-012 · ADR-013 | Architecture constraints governing provider abstraction, determinism, minimal dependencies, and human validation |

### Constraints

- Single-enterprise modular monolith with independent API and worker processes (ADR-001, ADR-005, ADR-011, INV-005, INV-018).
- PostgreSQL 16 is the authoritative structured application store; migrations are operator-invoked Alembic only (ADR-003, INV-006, INV-015).
- One initial LLM provider behind a provider-neutral interface; multi-provider routing is deferred (`blueprint.md` §13, ADR-008).
- No microservices, Redis, Kafka, vector database, RAG, PDF engine, object storage, n8n, or multi-agent orchestration in M5 (PRD §3.4, ADR-012, INV-017).
- CI (`.github/workflows/ci.yml`) must remain fast, secret-free, deterministic, and independent of live LLM API calls.
- Real supplier communications may not be processed without legal and data-governance approval (PRD NFR-DAT-04); M5 uses synthetic data (PRD FR-ING-08, NFR-DAT-05).

### Phase entry conditions

| Entry condition | Status (2026-12-18) | Evidence |
|---|---|---|
| M2 — Data Integration & Processing signed off (5 curated entities, provenance, exact identifier matching) | Satisfied | `system_design.md` §1, `src/app/modules/sourcing/persistence/models.py`, `reconciliation/identity.py` |
| M3 — Business Intelligence signed off (14 KPIs, `analytics_sourcing`, immutable `report_runs`, `DRAFT → VALIDATED → PUBLISHED` for executive reports) | Satisfied | `system_design.md` §1, `database/migrations/versions/0006`–`0008` |
| M4 — Predictive Analytics & Anomaly Detection signed off (stable deterministic signal contract available as optional narrative context) | Satisfied | `reports/docs/phases/m4/verification/stage_7_verification.md`, `implementation_roadmap.md` lines 218–224 |
| Representative supplier communication dataset available | **Not satisfied** (gap addressed by D-04 / `002`) | `data/synthetic/` holds structured entities only; `evaluation/llm/` is empty |
| Validation, taxonomy, confidence-routing, and human-review policies defined | **Not satisfied** (gaps addressed by D-06, D-07, D-08) | No communication schema, taxonomy, or `sourcing.approve` permission exists |

### Phase exit criteria (Roadmap §3 M5)

1. Classification and extraction capabilities have been evaluated against representative test data.
2. Structured outputs meet the required validation and entity-resolution controls.
3. Uncertain or consequential results are routed for human review.
4. Generated narratives remain consistent with validated KPIs and supporting evidence.
5. AI outputs are distinguishable from verified business data and approved decisions.
6. Quality and operational limitations are documented.

### Phase dependencies

- **Upstream:** M1 (bootstrap, registry, worker, auth, logging/correlation), M2 (curated entities, identifier normalization), M3 (validated KPIs, `report_runs`, `PublicationService`), M4 (optional read-only `sourcing.anomaly_signals` / `v_anomaly_signals` / `GET /api/v1/sourcing/anomaly-signals`).
- **Downstream:** M6 (Workflow Automation — consumes validated M5 communication/assessment outputs and triggers scheduled ingestion/reporting/n8n notifications/exception workflows) and M7 (Governance & Monitoring — consolidates end-to-end AI quality, cost, audit, and operational oversight).

---

## 2. Current State Audit

All findings below were verified directly against repository files on 2026-12-18.

### What exists

- **Platform Core (`src/app/core/`):** `bootstrap.py`, `config/settings.py`, `database.py`, `connectors/`, `correlation/`, `errors.py`, `health/`, `logging/`, `persistence/`, `registry/`, `reporting/`, `security/`. `core/reporting/types.py` is domain-neutral with zero Sourcing imports (enforced by `tests/test_core_reporting.py`).
- **Worker & job engine (`src/app/workers/`, `src/app/core/persistence/`):** Independent worker (`runner.py`, `dispatcher.py`, `sweeper.py`), `FOR UPDATE SKIP LOCKED`, `DEFAULT_CLAIM_LEASE = 5 min` (300 s, `job_store.py:37`), `DEFAULT_MAX_ATTEMPTS = 3`, exponential backoff `30s → 120s → 480s` (`job_state.py:34–85`), module-namespace owner check (`sourcing.*`). Handlers execute outside DB transactions. `JobStatus.NEEDS_REVIEW` exists in `VALID_TRANSITIONS` (`job_state.py:24, 31`) and is assigned by `job_store.py:362–364` strictly when stale-lease recovery exhausts `max_attempts`.
- **Sourcing module (`src/app/modules/sourcing/`):** `manifest.yaml` version `0.4.0` (capabilities: `health`, `ingestion`, `data_quality`, `entities`, `analytics`, `reporting`; permissions: `sourcing.read`, `sourcing.ingest`, `sourcing.report`, `sourcing.manage`). Registers 4 worker handlers: `sourcing.ingestion`, `sourcing.analytics_refresh`, `sourcing.anomaly_detection`, `sourcing.report_generation`.
- **Persistence (migrations `0001`–`0009`):**
  - `platform`: `module_registrations`, `jobs`, `job_attempts`, `idempotency_keys`.
  - `sourcing`: `ingestion_runs`, `source_records`, `validation_issues`, `suppliers`, `requisitions`, `quotes`, `purchase_orders`, `deliveries`, `anomaly_signals`.
  - `analytics_sourcing`: `refresh_runs`, `dim_suppliers`, `fact_requisitions`, `fact_quotes`, `fact_purchase_orders`, `fact_deliveries`, `fact_quarantined_records`, `agg_operational_kpis`, `agg_supplier_performance`, `agg_sla_compliance`, `agg_operational_risks`, `report_runs`, `v_report_runs`, `v_anomaly_signals` (plus M3 views).
- **Entity reconciliation primitive (`src/app/modules/sourcing/reconciliation/identity.py`):** Exact deterministic matching on `BUSINESS_IDENTIFIERS` (`requisition_number`, `quote_number`, `purchase_order_number`, `delivery_number`); suppliers carry `name`, `normalized_name_key`, `origin_external_record_id`, `country`, `category`. Step 3 (name + corroborating attributes) is explicitly disabled.
- **Reporting (`src/app/modules/sourcing/reporting/`, `api/reporting_routes.py`, `schemas/analytics.py`):**
  - `report_runs` has a `narrative JSONB NULL` column and `ReportDetailResponse.narrative` is already exposed in the Pydantic response model (`schemas/analytics.py:185`).
  - `PublicationService.validate_executive_report()` updates `monthly_executive_summary` from `DRAFT` using authenticated `identity.subject` (`api/reporting_routes.py:185–202`).
  - `_hidden_draft()` hides `DRAFT` reports from `sourcing.read`-only callers such as `executive_viewer` (`api/reporting_routes.py:207–211`).
  - `SourcingSettings.sourcing_report_generation_budget_seconds` defaults to `120` s (bounds `30–290`, leaving safety margin below the 300 s worker lease).
- **M4 anomaly signal contract (ready, deterministic-only):** `sourcing.anomaly_signals` (migration `0009`), `analytics_sourcing.v_anomaly_signals` (view-only for `bopf_bi_reader`), `AnomalyReadStore.list_signals()`, and `GET /api/v1/sourcing/anomaly-signals` (`sourcing.read`). M4 Stage 6 clean run (`2026-11-01`): 63 signals (5 `ANOMALY`, 58 `NORMAL`, 0 `INSUFFICIENT_DATA`). No ML model is deployed.
- **Synthetic sourcing data (`data/synthetic/`):** `generator.py`, `README.md`, and committed `manifest.json` for `synthetic-m4-reference` (seed `20261214`, cutoff `2026-11-30T23:59:00Z`, 18-month horizon: 12 suppliers `SYN-SUP-01..12`, 430 requisitions, 582 quotes, 430 POs, 448 deliveries; CSVs gitignored).
- **Security & logging:**
  - `src/app/core/security/permissions.py`: roles `platform_admin`, `operations_analyst`, `operations_manager`, `executive_viewer`, `integration_service`. Only `operations_manager` holds `sourcing.manage`.
  - `src/app/core/logging/filters.py`: recursive `SENSITIVE_FIELD_NAMES` redaction for credentials, tokens, cookies, API keys, passwords, private keys.
  - `src/app/modules/sourcing/config/sources.py`: `SecretResolver` resolves named secrets from environment variables (never YAML or API requests).
- **Dependencies & CI:**
  - `pyproject.toml`: `httpx>=0.27` and `pydantic>=2.9` are core runtime dependencies. Optional `llm` extra declares `["openai>=1.50", "langchain>=0.3", "langgraph>=0.2"]` (`uv.lock` resolves `openai 3.46.0`, `langchain 1.4.9`, `langgraph 1.2.20`, `httpx 0.28.1`, `pydantic 2.14.3`). No `google-genai`, `google-generativeai`, or `anthropic` package is declared.
  - `.github/workflows/ci.yml`: `uv lock --check`, `uv sync --locked --extra dev`, Ruff format/check, Mypy strict (`src tests`), Pytest against PostgreSQL 16 service container. Coverage floor is `70` (`pyproject.toml:90`). M4 baseline: 1,720 passed, 1 deselected (`qualification`), 94.24% coverage.
- **Empty placeholders:** `evaluation/llm/.gitkeep`, `workflows/n8n/.gitkeep`.

### What is missing

| Gap | Verification evidence | Significance for M5 |
|---|---|---|
| No LLM provider gateway or adapter | No `llm/` or `ai/` package in `src/`; ADR-008 unimplemented | Required before any LLM call (PF-08, ADR-008) |
| No LLM configuration or secret env vars | Absent from `core/config/settings.py`, `sourcing/config/settings.py`, `.env.example`, `docker-compose.yml` | Required for provider selection, keys, timeouts, budgets (INV-016) |
| No LLM execution / usage / cost persistence | Absent from `platform` and `sourcing` schemas | Required by PRD NFR-OBS-03, INV-014, Charter §9 |
| No supplier communication ingestion or persistence | No `supplier_messages` table; `ALLOWED_ENTITY_TYPES` in `sources.py:27–29` has only 5 ERP entities | Required for MVP-10 and FR-AI-01–08 |
| No synthetic supplier communication corpus or ground truth | `data/synthetic/` has structured entities only; `evaluation/llm/` has `.gitkeep` only | Blocks FR-AI-09/10, FR-AI-06 injection tests, and M5 entry/exit criteria |
| No classification taxonomy, extraction schema, or review-routing policy | No communication models or threshold config anywhere in `src/` or `config/` | Blocks FR-AI-01–05 and FR-HUM-01/07 |
| No report narrative generator, fact-sheet builder, or numeric verifier | `ReportSnapshotBuilder` builds deterministic snapshots only; does not read `anomaly_signals` | Blocks MVP-11, FR-REP-06/07 |
| No `sourcing.approve` permission | Absent from `core/security/permissions.py` and `sourcing/manifest.yaml` | Blocks PRD §4.3 / `blueprint.md` §8 alignment and distinct approval authority |
| No prompt / message-body / completion redaction keys | `core/logging/filters.py:18–36` covers auth/secret keys only | Needed for defense in depth against NFR-OBS-04 violations |
| No live provider qualification or offline LLM evaluation runner | `evaluation/llm/` empty; CI runs `--extra dev` only | Blocks evidence-based provider selection and M5 exit criterion #1 |

### Latent constraints, defects, and documentation drift

1. **Hard DB block on `report_runs.narrative`:** Migration `0007_sourcing_reports.py:290` defines `CHECK (narrative IS NULL)` (`ck_report_runs_narrative_null`), mirrored in `reporting/tables.py:127`. `ReportRunStore.complete_on_connection()` (`reporting/store.py:280`) explicitly writes `narrative=sa.null()`.
2. **Immutability trigger locks `report_runs.narrative` after completion:** `trg_report_runs_snapshot_immutable` (`0007_sourcing_reports.py:316–350`, line 338) raises `check_violation` on any update to `narrative` once `generation_status IN ('COMPLETED', 'FAILED')`.
3. **Existing M3 contract assertions exclude `narrative`:** `v_report_runs` (`0007:357–364`) omits `narrative`; `tests/test_sourcing_reporting_migration.py:24–41` asserts that exact 16-column contract. `ReportProjectionService.to_json()` (`projections.py:24–44`) omits `narrative`; `tests/test_sourcing_reporting_projections.py:87` and `tests/test_sourcing_reporting_publication.py:193` assert `"narrative"` is absent.
4. **Non-executive reports auto-publish:** `ReportGenerationHandler` (`reporting/handler.py:114–118`) sets `publication_status = "PUBLISHED"` immediately for `daily_operational_digest`, `weekly_supplier_performance`, and `on_demand`. Only `monthly_executive_summary` enters `DRAFT`.
5. **Executive publication allows `DRAFT → PUBLISHED` directly:** `PublicationService.validate_executive_report()` (`reporting/publication.py:52–65`) accepts either `VALIDATED` or `PUBLISHED` from `DRAFT` and has no `VALIDATED → PUBLISHED` transition.
6. **`JobStatus.NEEDS_REVIEW` is reserved for stale-lease exhaustion:** `job_store.py:362–364` transitions expired leases to `NEEDS_REVIEW` after `max_attempts`, and `VALID_TRANSITIONS[NEEDS_REVIEW]` is empty (`job_state.py:31`). Normal business-level human-review items must not reuse this job status (doing so conflates healthy AI extractions awaiting review with crashed jobs).
7. **Unjustified frameworks in `llm` extra:** `langchain>=0.3` and `langgraph>=0.2` are declared in `pyproject.toml:51–52` with no code consumer and no approved multi-agent requirement (PRD §3.4 defers multi-agent orchestration).
8. **Documentation drift (non-blocking, reconcile at M5 close):**
   - `system_design.md:26, 45` refers to `core/connection/` (actual file: `src/app/core/database.py`); line 36 labels the directory tree `(M3 realized)` and omits M4 packages/migration `0009`/`evaluation/ml/evaluate_anomalies.py`; ADR-004, ADR-006, ADR-008, and ADR-011 still carry `M0–M3 status` headers.
   - `blueprint.md:474–475` maps LLM to `M5–M6` and n8n to `M7`, whereas `implementation_roadmap.md` maps AI Intelligence to M5, n8n/workflow automation to M6, and Governance & Monitoring to M7.
   - `product_charter.md:493` cites `Gemini 3.8 Flash` pricing (USD 0.75 / USD 3.75 per 1M input/output tokens through 2026-12-31; USD 1.50 / USD 7.50 from 2027-01-01). Because today is 2026-12-18, that pricing and live model availability are **unverified** and must not be hard-coded or relied on without qualification against current provider docs.

---

## 3. Phase Scope and Requirement Assessment

### In scope

1. Minimal provider-neutral LLM gateway in Platform Core with one qualified external provider adapter, structured output validation, timeouts/retries, redaction-safe logging, and execution/usage metadata persistence.
2. Deterministic synthetic supplier communication corpus referencing M4 `synthetic-m4-reference` entity keys, with labeled ground truth, dev/held-out splits, and adversarial prompt-injection cases.
3. Sourcing-owned supplier communication ingestion, immutable raw message storage, versioned AI assessment storage (classification + extraction + deterministic entity resolution), composite review routing, and human-review recording (`sourcing.approve`).
4. Separate report narrative persistence and async generation over immutable M3 `report_runs` snapshots plus optional read-only M4 `sourcing.anomaly_signals` context, deterministic numeric/entity grounding verification, human validation, and executive publication gating.
5. Offline evaluation harness and committed summary reports measuring classification, extraction, entity resolution, injection resistance, narrative grounding, cost, and latency — plus deterministic CI regression tests.

### Out of scope (explicitly deferred)

- Real supplier mailbox integration (IMAP/Graph/Gmail) or processing real supplier communications (requires NFR-DAT-04 legal/governance sign-off).
- n8n workflows, scheduled polling/triggers, automated notifications, and escalation routing (**M6**).
- Exception-workflow tables (`status`, `assignee`, `escalation`, `resolution`) and automatic exception creation/severity overrides (**M6**).
- Autonomous updates to `sourcing.suppliers`, `requisitions`, `quotes`, `purchase_orders`, or `deliveries`, or any ERP/contractual/financial approval authority (FR-AI-07, FR-HUM-06).
- Multi-provider LLM routing/failover, RAG, vector databases, embeddings, semantic caching, PDF generation, object storage, or multi-agent orchestration (PRD §3.4, ADR-008, ADR-012, INV-017).
- Production OIDC/OAuth2 provider selection (`system_design.md` §3 `AUTH`).
- Enterprise-wide governance/cost dashboards (**M7**).

### Requirement tensions and ambiguities

| Tension / Ambiguity | Governing sources | How M5 resolves it |
|---|---|---|
| **`Should` capabilities trigger `Must` safety obligations:** FR-AI-01/02 and FR-REP-06 are `Should`, while FR-AI-03–07, FR-REP-07–08, and FR-HUM-01–07 are `Must` | PRD §6.5–6.7 | Any shipped LLM capability must include every attached `Must` validation, trust-boundary, and human-review control from day one |
| **`report_runs` immutability vs. narrative generation:** M3 locks `narrative IS NULL` and freezes terminal rows; LLM calls are slow and fallible | `0007_sourcing_reports.py:290, 338` vs. MVP-11 / FR-REP-06 | Resolved by D-07 (separate narrative table and job; deterministic reports remain immutable and resilient) |
| **PRD §6.4 #6 exception catalog vs. M6 boundary:** missing/ambiguous PO reference is named as an exception, yet exception workflows belong to M6 | PRD §6.4 #6 vs. Roadmap M5/M6 | Resolved by D-05.1 (deterministic flag + `PENDING_REVIEW` assessment state; no M6 exception tables) |
| **"Low-confidence" is undefined:** FR-AI-05 requires routing low-confidence results to human review, but LLM self-reported confidence is uncalibrated | PRD FR-AI-05, §8.3 vs. ADR-009 / INV-010 | Resolved by D-06.1 (deterministic composite routing rule; self-confidence is advisory only) |
| **Provider mismatch:** `product_charter.md` emphasizes Gemini (with an imminent 2027-01-01 price change); `pyproject.toml` declares `openai` (+ unused `langchain`/`langgraph`) | Charter §9–10 vs. `pyproject.toml` vs. ADR-008 | Resolved by D-01 (no framework wrapper) and D-02 (time-boxed qualification test before freezing provider/model) |
| **`sourcing.approve` missing vs. existing `sourcing.manage`:** PRD §4.3/Blueprint §8 expect `sourcing.approve`; code has `sourcing.manage` on executive validation | PRD §4.3 vs. `permissions.py` / `reporting_routes.py:190` | Resolved by D-08 |
| **Auto-published non-executive reports vs. narrative review:** M3 auto-publishes daily/weekly/on-demand reports; AI output still requires clear separation from verified data | `reporting/handler.py:114–118` vs. exit criterion #5 / FR-HUM-07 | Resolved by D-07 / D-07.2 (narratives carry their own `DRAFT → VALIDATED/REJECTED` status and `ai_generated: true` label) |
| **Missing numeric quality thresholds:** PRD §10.3 specifies metrics (`Macro-F1`, field exact match/F1, correction rate) without pass/fail thresholds | PRD §10.3, FR-AI-09/10 | Resolved by D-10 (propose working gates or calibrate-then-freeze baseline) |

### Assumptions and residual limitations

- Synthetic communication data validates pipeline correctness, contracts, grounding, and prompt-injection handling — **not** production accuracy on real supplier emails, attachments, or regional languages (disclosed in every evaluation report, matching M4's synthetic-data caveat).
- Attachment parsing (PDF/DOCX email attachments) is out of scope for M5; messages are plain-text subject/body envelopes.
- Existing `LocalTestTokenValidator` continues to back API RBAC tests until production OIDC/OAuth2 is selected.
- No manual operational baseline exists yet (PRD OD-02); M5 reports technical and quality metrics only and makes no ROI or time-savings claim.

### Latent architectural risks

- **LLM provider instability or pricing shifts** (especially around 2027-01-01) → mitigated by D-01 adapter boundary and D-02 qualification.
- **Hallucinated KPI values or silently altered dates/prices** → mitigated by D-06 exact validation/evidence spans, D-07.1 deterministic numeric verifier, and D-08 human review.
- **Prompt injection embedded in supplier messages** → mitigated by D-09 strict data/instruction separation, zero tool authority, output validation, and adversarial fixtures.
- **Sensitive content leaking into logs or API responses** → mitigated by D-09 redaction extension, minimized LLM payloads, and `executive_viewer` draft hiding.
- **Unbounded cost or worker lease exhaustion** → mitigated by D-01.2 timeouts/token caps/budget ceilings below the 300 s lease and D-01.1 usage tracking.

---

## 4. Candidate Feature Register

A candidate is a planning hypothesis, **not** authorization to implement. Feature boundaries are intentionally minimal and non-overlapping; no separate feature is created for `sourcing.approve` or API routes (both fold into their owning domain features).

**All five candidates approved/authorized (2026-12-18).** Authorization covers proceeding through the SDD/execution-plan stage gates for each feature; it does not bypass spec approval, plan approval, or task-level gates defined in §7.

| Candidate ID | Candidate feature | Requirement / need | Decisions | Dependencies | Primary acceptance evidence | SDD depth | Disposition |
|---|---|---|---|---|---|---|---|
| `001-llm-gateway` | Provider-neutral LLM gateway, single qualified adapter, redaction update, and `platform.llm_executions` metadata store | PF-08 · FR-AI-03 · NFR-OBS-03/04 · NFR-SEC-03/06 · ADR-008 · INV-002/003/011/016/017 | D-01 (.1, .2) · D-02 (.1) · D-03 · D-09 | M1 bootstrap, DB, logging | Unit/contract tests with fake adapter (valid/malformed output, timeout, rate-limit, auth fail, redaction); migration `0010` round-trip; API-cannot-import-LLM boundary test; qualification record | **Spec required** | **✅ Approved/Authorized (Batch 1, 2026-12-18)** |
| `002-communication-corpus` | Deterministic synthetic supplier communication generator, manifest with ground truth, split hygiene, and prompt-injection fixtures | Roadmap M5 dep. & exit #1 · FR-ING-08 · FR-AI-06/09/10 · NFR-DAT-05 | D-04 (.1) | M4 `synthetic-m4-reference` manifest | Byte-identical deterministic regeneration; manifest hash check; dev/eval zero-overlap check; `SYN-` / `data_origin=synthetic` labeling; entity-key parity vs. M4 | **Light spec** | **✅ Approved/Authorized (Batch 1, 2026-12-18)** |
| `003-communication-intelligence` | Supplier message ingestion/storage, versioned AI assessments, classification & extraction, exact entity resolution, composite review routing, and `sourcing.approve` human-review API | MVP-08/10 · FR-AI-01–08 · FR-HUM-01/03–07 · NFR-DAT-03 · INV-003/006/008–014/016 | D-03 · D-05 (.1) · D-06 (.1) · D-08 · D-09 | `001`, `002`, M2 entities & `identity.py` | Migration `0011` round-trip; duplicate-message idempotency; worker execution + retry recovery; exact/missing/ambiguous/mismatch resolution tests; prompt-injection tests; RBAC (`sourcing.approve` allowed/denied); zero mutation of curated ERP tables | **Spec required** | **✅ Approved/Authorized (Batch 2, 2026-12-18)** |
| `004-report-narratives` | Separate `report_narratives` table, async narrative job, fact-sheet builder (M3 snapshot + optional M4 anomaly signals), deterministic numeric verifier, human validation, and executive publication gate | MVP-11 · FR-REP-06–08 · FR-HUM-01/03–04/07 · M4→M5 signal contract · INV-006/008–012/014 | D-03 · D-07 (.1, .2) · D-08 · D-09 | `001`, M3 reporting, M4 anomaly signals (optional) | Migration `0012` round-trip (`report_runs` untouched); LLM-down leaves deterministic report intact; verifier rejects altered/invented numbers; executive validation blocks unvalidated/failed narrative; `ai_generated` provenance + draft hiding for `executive_viewer` | **Spec required** | **✅ Approved/Authorized (Batch 2, 2026-12-18)** |
| `005-llm-evaluation` | Offline evaluation runner (`evaluation/llm/`), committed JSON/Markdown summary reports, and CI deterministic regression contract | Roadmap M5 exit #1, #4, #6 · FR-AI-09/10 · PRD §10.3 · Charter §6/§8-E | D-04 · D-10 (.1) | `001`, `002`, `003`, `004` | Reproducible eval report on held-out split (Macro-F1, per-class P&R, confusion matrix, field exact match/F1, entity-res accuracy, injection bypass, narrative grounding, cost/latency, limitations); CI runs deterministic fake-adapter suite only | **Light spec** | **✅ Approved/Authorized (Batch 3, 2026-12-18)** |

### Candidate boundary notes

- **`001-llm-gateway`:** *Out of scope:* prompts, Sourcing taxonomy, multi-provider routing, LangChain/LangGraph orchestration. *Interfaces:* typed `LlmClient` protocol, strict Pydantic schema enforcement, `platform.llm_executions` append-only metadata table (`0010`).
- **`002-communication-corpus`:** *Out of scope:* real emails, attachments, database writes (loaded through `003` submission path). Generated message files are gitignored; generator, README, and manifest are committed (matching M4 `001-data-foundation`).
- **`003-communication-intelligence`:** *Out of scope:* M2 CSV/DB/REST pipeline changes, fuzzy matching, M6 exception-workflow tables, curated-entity mutations, outbound emails. Includes `sourcing.approve` in `permissions.py` + `manifest.yaml` (reused by `004`).
- **`004-report-narratives`:** *Out of scope:* altering `report_runs` constraints/trigger, altering `v_report_runs` (preserves M3 16-column contract), PDF rendering, changing M3 KPI formulas or M4 signal generation.
- **`005-llm-evaluation`:** *Out of scope:* MLflow coupling (`ml` extra), LLM-as-judge as ground truth, live API calls in CI, production ROI claims.

---

## 5. Decision Log Summary

| ID | Title | Parent | Scope / Impact | Approval Required | Status |
|---|---|---|---|---|---|
| D-01 | Platform LLM gateway boundary and dependency strategy | — | Platform Core contract, optional extras, import boundary | Yes | **✅ Approved (Batch 1, 2026-12-18)** |
| D-01.1 | LLM execution metadata and cost-tracking persistence | D-01 | New `platform.llm_executions` migration (`0010`) vs. Sourcing/logs | Yes (independent) | **✅ Approved (Batch 1, 2026-12-18)** |
| D-01.2 | Timeout, retry, token cap, and failure-classification policy | D-01 | Worker lease safety, fail-closed semantics, retry budget | Inherits D-01 | **✅ Approved (Batch 1, 2026-12-18)** |
| D-02 | Initial LLM provider, model selection, and qualification | — | External vendor, pricing/data terms, CI isolation | Yes (**Unresolved test** recommended) | **✅ Approved — Unresolved qualification recommended (Batch 1, 2026-12-18); provider ratified conditionally 2026-12-25: Google Gemini `gemini-3.8-flash` (see `001-llm-gateway/provider_qualification.md`)** |
| D-02.1 | Provider transport: direct `httpx` REST vs. official SDK | D-02 | Runtime dependency footprint and maintenance | Inherits D-02 (revisit post-qualification) | **✅ Approved (Batch 1, 2026-12-18); ratified 2026-12-25: direct `httpx` REST (Option A)** |
| D-03 | Asynchronous worker execution boundary | — | No API-inline LLM calls (INV-008 / ADR-005) | **No** (single viable option) | **✅ Approved (fixed constraint) (Batch 1, 2026-12-18)** |
| D-04 | Synthetic supplier communication corpus and real-data boundary | — | Dataset generation, labeling, M4 key linkage, NFR-DAT-04/05 | Yes | **✅ Approved (Batch 1, 2026-12-18)** |
| D-04.1 | Language scope and dev/eval split hygiene | D-04 | Corpus representativeness and leakage prevention | Inherits D-04 | **✅ Approved (Batch 1, 2026-12-18)** |
| D-05 | Communication persistence, ingestion path, and separation from ERP entities | — | Migration `0011`, API surface, assessment versioning | Yes | **✅ Approved (Batch 2, 2026-12-18)** |
| D-05.1 | Missing/ambiguous PO reference and M6 exception boundary | D-05 | Prevents M6 scope creep; preserves FR-AI-07 | Inherits D-05 | **✅ Approved (Batch 2, 2026-12-18)** |
| D-06 | Classification taxonomy, extraction schema, and exact entity resolution | — | Closed Pydantic contract, business-domain labels, `identity.py` reuse | Yes | **✅ Approved (Batch 2, 2026-12-18)** |
| D-06.1 | Composite confidence and human-review routing rule | D-06 | Operationalizes FR-AI-05 without trusting raw LLM confidence | Inherits D-06 (independent if thresholds disputed) | **✅ Approved (Batch 2, 2026-12-18)** |
| D-07 | Report narrative persistence and decoupled execution | — | Resolves `0007` DB lock; migration `0012` vs. altering `report_runs` | Yes | **✅ Approved (Batch 2, 2026-12-18)** |
| D-07.1 | Numeric grounding and deterministic claim verification | D-07 | Enforces FR-REP-07 mechanically | Inherits D-07 | **✅ Approved (Batch 2, 2026-12-18)** |
| D-07.2 | M4 anomaly signal context and executive publication gate | D-07 | Optional M4 input contract; `PublicationService` guard | Yes (independent) | **✅ Approved (Batch 2, 2026-12-18)** |
| D-08 | Human-review RBAC (`sourcing.approve`), audit trail, and draft visibility | — | `permissions.py`, `manifest.yaml`, approval authority, `executive_viewer` | Yes | **✅ Approved (Batch 2, 2026-12-18)** |
| D-09 | Untrusted input, prompt-injection, and log-redaction controls | — | `core/logging/filters.py`, prompt/data boundary, zero tool authority | **No** (single viable option) | **✅ Approved (fixed constraint) (Batch 2, 2026-12-18)** |
| D-10 | Evaluation harness, acceptance thresholds, and CI boundary | — | Quality release gates, CI determinism, synthetic caveat | Yes (thresholds) | **✅ Approved (Batch 3, 2026-12-18)** |
| D-10.1 | Evaluation artifact storage (committed JSON vs. MLflow) | D-10 | Avoids coupling LLM extra to `ml` extra (`mlflow`/`torch`) | Inherits D-10 | **✅ Approved (Batch 3, 2026-12-18)** |

Valid lifecycle statuses: `Proposed` · `Under Review` · `Approved` · `Rejected` · `Superseded` · `Implemented` · `Verified`.

### Recommended approval batches

| Batch | Decisions | Why this order |
|---|---|---|
| **Batch 1 — Foundation, Qualification & Data** | ✅ D-01 (.1, .2), D-02 (.1), D-03 (fixed), D-04 (.1) + nested D-01.1, D-01.2, D-02.1, D-04.1 | Approved as a foundation: platform Core contract, fake adapter, provider qualification probe, and deterministic synthetic corpus generation. Unlocks `001` gateway scaffolding, the time-boxed D-02 probe, and `002` corpus generation in parallel. |
| **Batch 2 — Domain Contracts, Narratives, RBAC & Safety** | ✅ D-05 (.1), D-06 (.1), D-07 (.1, .2), D-08, D-09 (fixed) + nested D-05.1, D-06.1, D-07.1, D-07.2 | Approved migrations `0011` and `0012`, closed taxonomy/schemas, entity-resolution rules, grounding verifier, executive publication gate, and `sourcing.approve` before drafting `003` and `004` specs. |
| **Batch 3 — Evaluation Gates** | ✅ D-10 (.1) + nested D-10.1 | Approved offline eval harness, artifact format, and pass/fail quality gates (either upfront working targets or calibrated after `002` corpus inspection) before `005` spec and Stage acceptance. |

---

## 6. Decisions

---

### D-01 — Platform LLM Gateway Boundary and Dependency Strategy

#### Question

Where should the provider-neutral LLM interface live, and should it wrap `langchain`/`langgraph` (already listed in `pyproject.toml`) or implement a minimal typed adapter?

#### Context

ADR-008 requires a provider-independent LLM interface with one initial provider so business modules do not embed provider-specific calls. Currently no `llm/` package exists in `src/`. `pyproject.toml:49–53` lists `openai>=1.50`, `langchain>=0.3`, and `langgraph>=0.2` in the optional `llm` extra, but nothing imports them, and multi-agent orchestration is explicitly deferred (PRD §3.4).

#### Governing requirements / invariants

- ADR-008 (provider-independent interface, one initial provider).
- ADR-012 / INV-017 (minimal dependencies and abstractions justified by concrete requirement).
- INV-002 / INV-003 (reusable domain-neutral mechanisms in Platform Core; no Sourcing logic in Core).
- INV-011 / PRD FR-AI-03 (bounded contracts and strict structured-output validation).
- PRD §3.4 (no multi-agent orchestration).

#### Options

- **Option A — Minimal typed gateway in `src/app/core/llm/` (no LangChain/LangGraph).** Define domain-neutral contracts (`LlmRequest`, `LlmResponse`, `LlmUsage`, normalized `LlmError` classes, `LlmClient` protocol), strict Pydantic structured-output parsing, timeout/retry wrapper, and telemetry emission — plus a deterministic fake adapter for tests and **one** real provider adapter behind the protocol. Remove `langchain` and `langgraph` from `pyproject.toml` `llm` extra (or leave deprecated note until lock update is approved).
- **Option B — Wrap `langchain` / `langgraph` inside `src/app/core/llm/`.** Use framework abstractions for prompts, schemas, and retries.
- **Option C — Keep LLM integration inside `src/app/modules/sourcing/` only.** Skip Platform Core until a second business module requests LLM access.

#### Trade-offs

| Criterion | Option A (minimal Core gateway) | Option B (`langchain`/`langgraph`) | Option C (Sourcing-only) |
|---|---|---|---|
| ADR-008 / INV-002 alignment | High — exact match | Poor — imports agent framework with zero multi-agent need | Partial — defers PF-08/ADR-008 |
| Dependency & supply-chain surface | Smallest (core `pydantic` + `httpx` or 1 SDK) | Large transitive tree, frequent breaking APIs | Smallest |
| Testability & failure transparency | High — explicit typed errors and exact payloads | Lower — hidden framework retries/prompts | High |
| Reusability for Finance/Inventory | High — zero Sourcing imports (enforced by test) | High, with heavy lock-in | Low — forces refactor later |

#### Recommendation

**Option A.** A small `src/app/core/llm/` package (protocol + Pydantic validator + normalized errors + usage/logging hooks + fake adapter + 1 real adapter) directly satisfies ADR-008 and PF-08 without adopting unneeded agent frameworks. Enforce zero Sourcing imports in `core/llm/` via a boundary test mirroring `tests/test_core_reporting.py`. Keep prompts and domain schemas exclusively in `src/app/modules/sourcing/` (Git-tracked, immutable per `prompt_version` string — no DB-editable prompt UI).

#### Approval

Yes — Human Project Owner / Technical Owner (establishes a Platform Core contract and governs removal/non-use of `langchain`/`langgraph` in `pyproject.toml`).

#### Decision status

**✅ Approved** (Batch 1, 2026-12-18).

#### Consequences

- `src/app/core/llm/` owns transport-neutral types, validation, errors, timeouts, redaction-safe telemetry, and fake test adapter; zero Sourcing imports.
- `langchain` and `langgraph` are **not** used in M5 runtime code (removal from `pyproject.toml`/`uv.lock` handled in `001` only if approved).
- Prompts live as versioned code/template files inside `src/app/modules/sourcing/`, referenced by `prompt_version`.

---

#### Nested decision D-01.1 — LLM Execution Metadata and Cost-Tracking Persistence

- **Inherits:** D-01 (`core/llm/` remains domain-neutral; no raw prompt/completion bodies persisted in platform tables).
- **Question:** Where should LLM execution metadata (provider, model, `prompt_version`, `schema_version`, input/output token counts, estimated cost USD + pricing-version tag, latency ms, outcome, normalized error code, `correlation_id`, `module_id`, `job_id`, timestamp — **never** raw prompts, raw supplier bodies, or secrets) be stored?
- **Governing constraints:** PRD NFR-OBS-03 (capture model/provider version, outcome, usage/cost), NFR-OBS-04 (no indiscriminate raw prompts), INV-003 (no business data in `platform`), INV-006 (PostgreSQL authoritative store), INV-014 (traceability), Product Charter §9 (token tracking by model and business process).
- **Options:**
  - **Option A — Append-only `platform.llm_executions` table (migration `0010`).** Domain-neutral metadata table owned by Platform Core; Sourcing assessments and narratives hold an optional FK/UUID reference to `execution_id`.
  - **Option B — Embed usage columns inside Sourcing tables only.** No new `platform` table, but duplicated across assessments and narratives and unavailable to future modules.
  - **Option C — Structured logs only.** No DB table, but cost/token rollups and failed-call auditing cannot be queried transactionally for M7.
- **Recommendation:** **Option A.** Keeps `platform` strictly metadata-only (same pattern as `platform.jobs` and `platform.job_attempts`), supports M7 cost/failure monitoring across modules, and captures failed calls even when no domain assessment row is created.
- **Approval:** **Yes — independent approval required** (adds a new `platform` schema table and migration `0010`).
- **Status:** **✅ Approved** (Batch 1, 2026-12-18).

#### Nested decision D-01.2 — Timeout, Retry, Token Cap, and Failure-Classification Policy

- **Inherits:** D-01 and existing worker constraints (`job_store.py:37` 300 s lease, `job_state.py` `30s → 120s → 480s` backoff, `max_attempts=3`).
- **Question:** How should in-call timeouts, token caps, retries, and malformed-output errors behave between the gateway and the worker?
- **Governing constraints:** INV-008, INV-009, ADR-005, `blueprint.md` §9 ("LLM unavailable: no unvalidated result accepted; job fails with explicit error"), `blueprint.md` §10 mandatory tests #5 (malformed output rejected) and #6 (rate-limit bounded retry).
- **Policy (recommended default):**
  - Hard per-call HTTP timeout (e.g., `30 s` default, configurable via settings) and per-job wall-clock budget `<= 240 s` (strictly below the `300 s` worker lease, matching M2/M3 `<= 290 s` convention).
  - Hard `max_input_chars` and `max_output_tokens` caps enforced before every call (configured in settings; reject oversized input with explicit error code rather than silently truncating business figures).
  - **Error classification:**
    - `PermanentJobError` (no retry): invalid API credentials/config, model not found, input-size limit exceeded, content/safety refusal, malformed JSON or Pydantic schema-validation failure (0 silent repair retries on safety/refusal; schema validation rejects immediately rather than coercing).
    - `TransientJobError` (bounded retry via worker backoff `30s → 120s → 480s`): HTTP `429` rate limit (honoring bounded `Retry-After` if within budget), `5xx`, network timeout/reset.
  - **Gateway-level retries:** `0` (let the existing durable worker retry loop handle retries with persistent attempt records, avoiding nested retry amplification `in_call × worker`). Record every failed attempt in `platform.llm_executions`.
- **Approval:** Inherits D-01 (no separate approval required unless owner wants 1 schema-repair retry before permanent failure).
- **Status:** **✅ Approved** (Batch 1, 2026-12-18).

---

### D-02 — Initial LLM Provider, Model Selection, and Structured-Output Qualification

#### Question

Which single initial LLM provider and model should M5 integrate, and should the choice be locked now or resolved via a short evidence-based qualification test?

#### Context

ADR-008 specifies one initial provider. The repository has a mismatch: `product_charter.md` (§9–10) highlights Gemini API (citing unverified `Gemini 3.8 Flash` pricing with a doubling scheduled on 2027-01-01, 13 days from today) alongside OpenAI API, while `pyproject.toml` declares `openai>=1.50` and no Gemini SDK. No API credentials, live structured-output test, or provider data-retention check exist in the repository.

#### Governing requirements / invariants

- ADR-008 (one initial provider behind interface).
- INV-011 / FR-AI-03 (reliable structured JSON schema compliance).
- INV-016 / NFR-SEC-03 / NFR-DAT-03 (API key management, provider data-use/retention terms).
- Charter §9 (check current model pricing rather than hard-coding stale estimates).

#### Options

- **Option A — Select OpenAI API immediately.** Already listed in `pyproject.toml` `llm` extra (`openai 3.46.0` locked). Still requires verifying current model ID, structured-output behavior, pricing, and data-retention terms.
- **Option B — Select Google Gemini API immediately.** Aligns with Charter §9 reference estimate, but requires adding a SDK or `httpx` REST adapter and verifying current model ID, availability, and post-2026-12-31 pricing.
- **Option C — Offline deterministic stub adapter only (no live provider in M5).** Proves architecture and contracts at zero API cost, but does **not** evaluate real LLM classification, extraction, or narrative quality (fails M5 exit criterion #1 for live AI behavior).
- **Option D — Unresolved: run a time-boxed qualification test before freezing provider/model.** Build `core/llm/` protocol + fake adapter first, then run a single bounded probe (~25–30 representative `002` dev-split synthetic messages + 2 report fact sheets) against **at most two** candidate models (e.g., one current OpenAI structured-output model and one current Gemini Flash-class model — exact model IDs and published pricing verified live at probe time). Measure: (1) strict JSON-schema compliance rate, (2) preliminary extraction/classification accuracy, (3) p50/p95 latency, (4) USD cost per 1,000 messages under current published pricing, (5) API data-retention / zero-training terms, and (6) injection compliance under adversarial probes. Record results in a short qualification artifact and ratify the winning single provider.

#### Trade-offs

Picking A or B right now relies on unverified pricing, retention terms, and structured-output reliability (risking rework before Stage 6). Option C leaves core M5 value unproven. Option D costs minimal time and pennies in synthetic API calls, produces auditable evidence, and cleanly separates the provider-neutral architecture (`001`) from vendor lock-in.

#### Recommendation

**Option D (Unresolved — qualification test).** Regardless of the winning live provider, **automated CI tests always use the deterministic fake/recorded adapter** (zero API keys, zero network calls, zero cost in CI). If no provider API key is authorized or available when the probe runs, escalate explicitly — Option C may only be adopted via a renewed human scope decision acknowledging exit criterion #1 limitation.

#### Approval

Yes — Human Project Owner (selects vendor/cost posture and authorizes any live API key & probe budget).

#### Decision status

**✅ Approved — Unresolved qualification recommended** (Batch 1, 2026-12-18). **Qualification ratified conditionally 2026-12-25:** Google Gemini `gemini-3.8-flash` (evidence in `001-llm-gateway/provider_qualification.md`; paid-tier quota required before Stage 6).

#### Consequences

- `001-llm-gateway` designs strictly against the protocol; the concrete provider adapter is frozen only after the qualification report is approved.
- Provider name, model ID, pricing snapshot version, and base URL/endpoint are configuration values (not hard-coded business logic), with API key read from env var (`SecretResolver` convention).

---

#### Nested decision D-02.1 — Provider Transport: Direct `httpx` REST vs. Official Provider SDK

- **Inherits:** D-02 (one adapter only; zero provider leakage outside `src/app/core/llm/adapters/`).
- **Question:** Should the single qualified provider adapter call the provider's HTTPS API directly via `httpx` (already a core runtime dependency) or use the vendor's official Python SDK (optional extra)?
- **Options:**
  - **Option A — Direct `httpx` adapter.** Zero extra runtime dependency, full control over timeouts/redaction/headers/exact wire payloads, smaller Docker image. Small cost: ~100–150 lines of typed request/response parsing.
  - **Option B — Official SDK (`openai` or `google-genai`) in `llm` extra.** Maintained schema helpers and error types, but adds optional-extra install/CI-drift surface and may hide retry loops unless explicitly disabled (`max_retries=0`).
- **Recommendation:** Revisit concretely once D-02 names the provider; lean toward **Option A (`httpx`)** for one simple stateless structured-output endpoint (zero hidden SDK retries, zero new runtime dependency, consistent with INV-017). If the winning provider's structured-output API requires complex SDK-side helpers, approve Option B explicitly in the qualification record.
- **Approval:** Inherits D-02 (ratified alongside the D-02 qualification result).
- **Status:** **✅ Approved** (Batch 1, 2026-12-18). **Ratified 2026-12-25: Option A (`httpx`)** for the Gemini adapter.

---

### D-03 — Asynchronous Worker Execution Boundary

> **No approval required — only one viable option exists under the applicable constraints.**

#### Question

Do LLM classification, extraction, and report narrative generation run inline during FastAPI requests or asynchronously in the independent worker process?

#### Context

External LLM requests take seconds to tens of seconds, fail transiently, and require retry/budget management. FastAPI handlers in M1–M4 already delegate ingestion, analytics refresh, anomaly detection, and report generation to `JobDispatcher` (`src/app/workers/`).

#### Governing requirements / invariants

- INV-008 / ADR-005 (long-running execution must run outside the synchronous API lifecycle via the durable job mechanism).
- PRD FR-OPS-02, NFR-PER-01, NFR-PER-02 (submission returns `job_id` immediately without waiting for completion).

#### Options

No materially viable alternative exists. Synchronous API-inline LLM execution directly violates INV-008, ADR-005, and NFR-PER-01/02.

#### Recommendation

Execute **every** live LLM call inside registered Sourcing worker handlers (`sourcing.message_processing`, `sourcing.report_narrative_generation`). API endpoints handle idempotent submission (`HTTP 201` created / `HTTP 200` duplicate replay), read queries, and human-review state transitions only.

#### Approval

No approval required — only one viable option exists under the applicable constraints.

#### Decision status

**✅ Approved (fixed constraint) (Batch 1, 2026-12-18).**

#### Consequences

- FastAPI routers and request-path modules must never import `app.core.llm` adapters or invoke external LLM endpoints (enforced by an import-boundary test).
- Both handlers register through `SourcingModuleContract.register_job_handlers()` under owner `"sourcing"`.

---

### D-04 — Synthetic Supplier Communication Corpus and Real-Data Governance

#### Question

What supplier communication dataset does M5 use to develop, test entity resolution and prompt-injection defenses, and evaluate quality — without violating real-data legal constraints?

#### Context

`data/synthetic/` contains M4's 18-month structured sourcing entities (`synthetic-m4-reference`: 12 `SYN-SUP-*` suppliers, 430 POs, 582 quotes, 448 deliveries; cutoff `2026-11-30T23:59:00Z`), but zero supplier messages exist in the repo and `evaluation/llm/` is empty.

#### Governing requirements / invariants

- PRD FR-ING-08 (simulated email data unless an authorized mailbox exists).
- PRD NFR-DAT-04 (legal and data-governance approval required before processing real supplier communications).
- PRD NFR-DAT-05 (synthetic data must be visibly distinguishable from real data).
- PRD FR-AI-06, FR-AI-09, FR-AI-10 (adversarial injection cases; Macro-F1 / per-class P&R; field exact match / F1).
- INV-006 / INV-014 (evaluation ground truth is not an operational store; provenance preserved).

#### Options

- **Option A — Deterministic synthetic corpus generator linked to `synthetic-m4-reference` keys.** Mirror M4's `data/synthetic/` convention: commit `generator.py`, `README.md`, and `manifest.json` (parameters hash, split assignments, ground-truth classification/extraction/entity-link labels, injection taxonomy); gitignore generated message files. Include ~200–300 messages spanning every closed classification class (including `other_unknown`), realistic noise (signatures, quoted replies, varied date/currency formats, typos, partial updates), missing/ambiguous/mismatched PO references, conflicting numbers, and ~15–20 dedicated prompt-injection messages.
- **Option B — Small hand-authored fixture JSON (~20–30 messages).** Too small for meaningful per-class precision/recall or leak-free dev/eval splitting.
- **Option C — Wait for real supplier mailbox and legal sign-off.** Blocks M5 indefinitely despite FR-ING-08 explicitly approving simulation for the MVP.

#### Trade-offs

Option A yields repeatable, leak-free, grounded entity-resolution testing against actual M4 records (`SYN-PO-*`, `SYN-QTN-*`, `SYN-DLV-*`, `SYN-SUP-*`), clearly tagged `data_origin = "synthetic"`, with modest effort. Its limitation — templated synthetic prose cannot stand in for messy real supplier emails — must be carried forward explicitly in M5 evaluation reports (same discipline as M4).

#### Recommendation

**Option A.**

#### Approval

Yes — Human Project Owner (approves synthetic corpus scope, target volume, edge cases, and injection scenarios).

#### Decision status

**✅ Approved** (Batch 1, 2026-12-18).

#### Consequences

- Zero real supplier emails enter the repository, database, or external LLM providers.
- Every synthetic message carries `source_id = "synthetic_communications"` and `data_origin = "synthetic"`.
- Generator produces deterministic, byte-identical output and references only real keys from `data/synthetic/manifest.json`.

---

#### Nested decision D-04.1 — Language Scope and Dev/Eval Split Hygiene

- **Inherits:** D-04.
- **Question:** Should the synthetic corpus be English-only or bilingual (e.g., English + Spanish), and how is prompt-tuning leakage prevented?
- **Context:** Neither PRD nor Charter specifies multilingual communications (the only regional note is an illustrative salary disclaimer in Charter §7). Adding a second language halves per-class evaluation sample counts unless volume doubles.
- **Recommendation:** **English-only** for M5 MVP evaluation, explicitly recorded as a limitation (multilingual evaluation required before processing non-English real mailboxes). Partition strictly into a **dev split** (~30% — allowed for prompt design and D-02 qualification probe) and a **held-out eval split** (~70% — never embedded as few-shot prompt examples; used only for formal `005` scoring).
- **Approval:** Inherits D-04 (flag if business stakeholder requires non-English messages in M5).
- **Status:** **✅ Approved** (Batch 1, 2026-12-18).

---

### D-05 — Supplier Communication Persistence, Ingestion Path, and ERP Separation

#### Question

How are raw supplier communications ingested, deduplicated, persisted, and linked to AI assessments without mutating curated ERP entities or breaking M2's ingestion pipeline?

#### Context

No `supplier_messages` table exists (`sourcing/persistence/models.py` covers 5 ERP entities + ingestion/validation/anomaly tables). `config/sourcing/sources.py:27–29` restricts `ALLOWED_ENTITY_TYPES` to those 5 structured entities processed by M2's deterministic Pandera/28-rule tabular pipeline. PRD §7.2 names `Supplier Message` as a core entity; FR-AI-07/08 forbid AI from overwriting authoritative records while retaining original message + processing result references.

#### Governing requirements / invariants

- INV-003 (Sourcing schema owns Sourcing entities).
- INV-006 (PostgreSQL authoritative store).
- INV-009 (idempotent ingestion and duplicate-tolerant processing).
- INV-011 / INV-013 / INV-014 (separate untrusted raw input from versioned AI output and human review).
- PRD FR-AI-07, FR-AI-08, FR-HUM-03, NFR-DAT-03, NFR-DAT-05.
- M5 exit criterion #5 (AI outputs distinguishable from verified business data and approved decisions).

#### Options

- **Option A — Dedicated Sourcing tables (migration `0011_sourcing_communications`) + dedicated submission route.**
  - `sourcing.supplier_messages` (immutable untrusted source record): `message_id` (PK), `source_id`, `external_message_id`, `content_sha256`, `received_at`, `sender_identifier`, `subject`, `body`, `data_origin`, `submitted_by`, `correlation_id`, `created_at`. Unique `(source_id, external_message_id)` for idempotent ingestion (INV-009).
  - `sourcing.message_ai_assessments` (append-only versioned AI result; multiple rows per `message_id` allowed across prompt/model reruns, unique `(message_id, job_id)` or natural idempotency key): `assessment_id` (PK), `message_id` (FK), `llm_execution_id` (reference to `platform.llm_executions`), `job_id`, `correlation_id`, `prompt_version`, `schema_version`, `model_id`, `classification` (JSONB or typed columns), `extracted_fields` (JSONB), `evidence_spans` (JSONB), `entity_resolution` (JSONB), `validation_checks` (JSONB), `requires_review` (bool), `review_reasons` (JSONB), `review_status` (`NOT_REQUIRED` | `PENDING_REVIEW` | `APPROVED` | `REJECTED` | `CORRECTED`), `reviewed_by`, `reviewed_at`, `review_correlation_id`, `review_notes`, `corrected_payload` (JSONB, nullable), `created_at`.
  - Ingestion via `POST /api/v1/sourcing/messages` (returns `201` + `message_id` + `job_id`, or `200` on duplicate `(source_id, external_message_id)` with same content hash; `409` on conflicting body for same external ID) + read endpoints (`GET /api/v1/sourcing/messages`, `GET /api/v1/sourcing/messages/{id}`). Worker handler: `sourcing.message_processing` (sets job `SUCCEEDED` once the assessment is persisted — **never** `JobStatus.NEEDS_REVIEW`, which `job_store.py:363` reserves for stale-lease recovery exhaustion).
- **Option B — Extend M2's `source_records` / `sources.yaml` pipeline with a 6th `entity_type`.** Couples unstructured free-text and async LLM calls into M2's deterministic tabular validation/reconciliation pipeline.
- **Option C — Single combined table overwriting AI columns in place.** Loses version history, prevents prompt/model A/B evaluation reruns, and blurs untrusted source data with AI interpretation.

#### Trade-offs

Option A cleanly isolates M5 from M2 regressions, preserves immutable raw provenance, supports prompt/model version comparisons, and makes AI vs. verified ERP state visually and structurally unmistakable. No speculative `analytics_sourcing` BI view is created in M5 because no Power BI consumer is requested for raw supplier messages (INV-002 / INV-017).

#### Recommendation

**Option A.**

#### Approval

Yes — Human Project Owner (introduces migration `0011` and new Sourcing API contracts).

#### Decision status

**✅ Approved** (Batch 2, 2026-12-18).

#### Consequences

- Zero changes to M2's 5-entity ingestion tables or `sources.yaml` contract.
- Zero writes to `sourcing.suppliers`, `requisitions`, `quotes`, `purchase_orders`, or `deliveries`.
- Technical job outcome (`platform.jobs.status = SUCCEEDED`) stays strictly separated from business review state (`message_ai_assessments.review_status = PENDING_REVIEW`).

---

#### Nested decision D-05.1 — Missing/Ambiguous PO Reference and M6 Exception Boundary

- **Inherits:** D-05 (no exception-workflow tables; zero autonomous writes to ERP entities).
- **Question:** PRD §6.4 #6 lists "supplier communication with missing or ambiguous purchase order reference" in the exception catalog. Should M5 create exception-workflow rows (`status`, `assignee`, `escalation`) for those messages?
- **Recommendation:** **No.** Mirror M4 D-03's clean boundary: M5 records deterministic resolution outcomes (`MATCHED`, `MISSING_REFERENCE`, `UNRESOLVED`, `AMBIGUOUS`, `SUPPLIER_MISMATCH`) inside `message_ai_assessments.entity_resolution` and routes them to `PENDING_REVIEW`. M6 owns full exception tables, assignment, escalation, and n8n notification workflows consuming these persisted records.
- **Approval:** Inherits D-05.
- **Status:** **✅ Approved** (Batch 2, 2026-12-18).

---

### D-06 — Classification Taxonomy, Extraction Schema, and Exact Entity Resolution

#### Question

What closed classification taxonomy and extraction schema govern supplier communications, and how are extracted entity references resolved against curated Sourcing records?

#### Context

PRD FR-AI-01/02/03/04 specify classifying by purpose, urgency, and intent; extracting dates, quantities, prices, and document references; validating against a schema; and checking references against available records. `src/app/modules/sourcing/reconciliation/identity.py` already implements exact deterministic identifier matching and disables fuzzy matching (ADR-009).

#### Governing requirements / invariants

- PRD FR-AI-01–04, FR-DAT-08 (never silently convert ambiguous matches into confirmed relationships).
- ADR-009 / INV-010 (deterministic matching; no probabilistic linking or authoritative severity decisions).
- INV-011 / INV-013 (strict schema, nullable fields instead of fabrication, verbatim source evidence).
- INV-017 (no vector/embedding similarity service).

#### Options

- **Taxonomy & schema (closed versioned Pydantic models, `extra="forbid"`, nullable where absent):**
  - *Purpose / intent* (proposed MVP set for business-owner ratification): `delivery_delay`, `delivery_confirmation`, `shipment_update`, `price_change_or_quotation`, `quantity_discrepancy`, `po_clarification_request`, `general_inquiry`, `other_unknown`.
  - *Suggested urgency* (advisory only — **not** authoritative exception severity): `low`, `medium`, `high`, `critical`, `unknown`.
  - *Extracted fields:* `referenced_po_numbers`, `referenced_quote_numbers`, `referenced_requisition_numbers`, `referenced_delivery_numbers` (lists of strings); `mentioned_supplier_name` (nullable string); `mentioned_dates` (`date` ISO + role: `new_committed_date`, `shipped_date`, `delivered_date`, `quote_valid_until`, `other`); `mentioned_quantities` (`Decimal` > 0 + unit); `mentioned_prices` (`Decimal` >= 0 + ISO-4217 3-letter currency + basis: `unit` | `total` | `unspecified`); `evidence_spans` (verbatim substrings from raw body supporting each extracted claim/class — deterministically verified via exact/normalized substring match against `supplier_messages.body`).
- **Entity resolution:**
  - **Option A — Exact deterministic lookup only.** Reuse Sourcing's normalized identifier matching against `sourcing.purchase_orders.purchase_order_number`, `quotes.quote_number`, `requisitions.requisition_number`, `deliveries.delivery_number`, and `suppliers.normalized_name_key`. Outcomes per reference: `MATCHED` (exactly 1 hit), `UNRESOLVED` (0 hits), `AMBIGUOUS` (>1 hits), plus cross-entity `SUPPLIER_MISMATCH` if both PO and supplier resolve inconsistently, and `MISSING_REFERENCE` when a PO-requiring intent (`delivery_delay`, `delivery_confirmation`, `shipment_update`, `quantity_discrepancy`, `po_clarification_request`) cites no PO number.
  - **Option B — Fuzzy string or embedding-based matching.** Adds false-link risk and violates FR-DAT-08 / ADR-009 / INV-017.

#### Trade-offs

Option A guarantees reproducible, auditable links and reuses M2's established rule set. Unmatched abbreviations or typos surface explicitly as `UNRESOLVED` for human review rather than silently attaching a price change or delay to the wrong PO.

#### Recommendation

**Option A** with the proposed closed MVP taxonomy (ratify exact intent labels during Batch 2 review). Version both `prompt_version` and `schema_version` (`1.0.0`).

#### Approval

Yes — Human Project Owner / Business Owner (ratifies domain intent labels, urgency scale, and extracted field contract).

#### Decision status

**✅ Approved** (Batch 2, 2026-12-18).

#### Consequences

- Schema validation rejects unknown enum values, extra fields, malformed currencies/dates, and negative prices/quantities.
- Any `evidence_span` not found verbatim in the stored message body fails deterministic validation and triggers review.
- `suggested_urgency` is explicitly labeled advisory and never overrides exception severity.

---

#### Nested decision D-06.1 — Composite Confidence and Human-Review Routing Rule

- **Inherits:** D-06, ADR-009, INV-010, INV-012.
- **Question:** How does M5 determine "low-confidence" (PRD FR-AI-05) without relying solely on an uncalibrated LLM self-reported confidence score?
- **Options:**
  - **Option A — Deterministic composite routing policy (config YAML, analogous to `config/anomaly_thresholds.yaml`).** Route `review_status = PENDING_REVIEW` (with explicit `review_reasons`) if **any** condition triggers:
    1. Classification is `other_unknown`.
    2. Intent is consequential per policy (e.g., `price_change_or_quotation`, `delivery_delay`, `quantity_discrepancy` — INV-012 / FR-HUM-07).
    3. Entity resolution yields `MISSING_REFERENCE`, `UNRESOLVED`, `AMBIGUOUS`, or `SUPPLIER_MISMATCH`.
    4. Any deterministic check fails (unverified `evidence_span`, invalid currency/unit, conflicting extracted values for the same field).
    5. Advisory model self-reported confidence (if returned) is below a YAML-configured threshold (conservative initial default, e.g., `0.80`, revisited after `005` calibration).
  - **Option B — Single LLM self-reported confidence threshold.** Fails safety when a model is confidently wrong or miscalibrated.
- **Recommendation:** **Option A.** Makes routing deterministic, explainable, and independently unit-testable, while allowing the advisory confidence threshold to remain configurable without code changes.
- **Approval:** Inherits D-06 (independent approval only if the consequential-intent list or default threshold is disputed).
- **Status:** **✅ Approved** (Batch 2, 2026-12-18).

---

### D-07 — Report Narrative Persistence and Decoupled Execution

#### Question

How should LLM-generated report narratives be stored and executed given that `analytics_sourcing.report_runs` enforces `CHECK (narrative IS NULL)` and freezes `narrative` via trigger after completion?

#### Context

Verified audit findings:
1. `0007_sourcing_reports.py:290` enforces `ck_report_runs_narrative_null` (`narrative IS NULL`).
2. `trg_report_runs_snapshot_immutable` (`0007:316–350`, line 338) blocks updating `narrative` after `generation_status IN ('COMPLETED', 'FAILED')`.
3. `v_report_runs` (`0007:357–364`) omits `narrative`, enforced by `tests/test_sourcing_reporting_migration.py:24–41`.
4. `ReportProjectionService.to_json()` omits `narrative`, enforced by `tests/test_sourcing_reporting_projections.py:87` and `tests/test_sourcing_reporting_publication.py:193`.
5. `ReportGenerationHandler` uses a `120 s` budget (`sourcing_report_generation_budget_seconds`) and auto-publishes non-executive reports to `PUBLISHED`.

#### Governing requirements / invariants

- PRD MVP-11, FR-REP-06–08, FR-HUM-01/03/07.
- INV-006, INV-008, INV-009, INV-011, INV-012, INV-014, INV-015.
- M3 regression safety (preserve immutable report snapshot contract and deterministic reporting availability during LLM outages).

#### Options

- **Option A — Additive `analytics_sourcing.report_narratives` table (migration `0012`) + separate worker job (`sourcing.report_narrative_generation`).** Leave `report_runs`, `ck_report_runs_narrative_null`, `trg_report_runs_snapshot_immutable`, and `v_report_runs` untouched. Each narrative revision references `report_run_id`, `analytics_refresh_run_id`, `data_cutoff_at`, `llm_execution_id`, `job_id`, `revision_number`, `prompt_version`, `schema_version`, `model_id`, `fact_sheet_hash`, `sections` (JSONB), `cited_facts` (JSONB), `grounding_status` (`PASSED` | `FAILED`), `grounding_errors` (JSONB), `anomaly_context_included` (bool), `review_status` (`DRAFT` | `VALIDATED` | `REJECTED`), `reviewed_by`, `reviewed_at`, `review_correlation_id`, `review_notes`, `created_at`. Deterministic reports always succeed even when the LLM provider is down; narratives can be generated on demand, retried, rejected, and regenerated without creating new report revisions. Expose latest narrative metadata cleanly via `GET /api/v1/sourcing/reports/{id}/narratives` (and optional `ai_generated: true` summary field without breaking M3 `to_json()` / `v_report_runs` contracts).
- **Option B — Drop `ck_report_runs_narrative_null` and call LLM inside `sourcing.report_generation` before `COMPLETED`.** Couples deterministic report reliability and budget to an external LLM API, breaks M3 snapshot immutability on regeneration, and leaves no revision/rejection audit trail.
- **Option C — Drop `ck_report_runs_narrative_null` and weaken the immutability trigger to allow post-completion updates to `narrative`.** Weakens M3's DB-enforced immutability invariant and mixes immutable snapshot state with mutable review state.

#### Trade-offs

Option A avoids every M3 schema/trigger/test regression, keeps reporting operational under LLM outages, supports multiple narrative revisions and explicit `GROUNDING_FAILED` / `REJECTED` records, and cleanly preserves `ai_generated` provenance. Cost: one small additive table and one additional job handler/endpoint set.

#### Recommendation

**Option A.**

#### Approval

Yes — Human Project Owner (introduces migration `0012` and keeps `report_runs` immutable).

#### Decision status

**✅ Approved** (Batch 2, 2026-12-18).

#### Consequences

- `report_runs`, `ck_report_runs_narrative_null`, `trg_report_runs_snapshot_immutable`, and `v_report_runs` remain unchanged.
- `POST /api/v1/sourcing/reports/{id}/narratives` submits `sourcing.report_narrative_generation` idempotently (`sourcing.report`).
- Report exports remain backward-compatible unless an explicit narrative export parameter is requested (separately labeled AI-generated + review status).
- Leave the unused `report_runs.narrative` column documented as intentionally reserved/unused by M5 (do not drop it — INV-015 additive compatibility).

---

#### Nested decision D-07.1 — Numeric Grounding and Deterministic Claim Verification

- **Inherits:** D-07, ADR-009, INV-010, INV-011, PRD FR-REP-07.
- **Question:** How do we mechanically prevent narratives from inventing, altering, or independently calculating KPI figures?
- **Options:**
  - **Option A — Closed fact sheet + structured claim-slot output + deterministic post-generation verifier.**
    1. Build a deterministic, hashed `fact_sheet` exclusively from the immutable `report_runs` row (`kpi_snapshot`, `risk_summary`, `evidence_refs`, period, cutoff, catalog versions) plus optional M4 signals (D-07.2). Pre-compute any allowed formatting variants (e.g., ratio `0.9200` and percentage `92.0%`) in Python — **never** ask the LLM to calculate sums, deltas, or percentages.
    2. Require structured JSON output with discrete `sections` (`summary`, `kpi_highlights`, `risk_and_anomalies`, `limitations`) where every claim carries `text` and `fact_refs` pointing to valid `fact_key` entries from `fact_sheet`.
    3. Run a deterministic verifier parsing numeric tokens (integers, decimals, percentages, currency amounts, counts, dates) and entity/KPI identifiers from generated text: every token must match a value bound to that claim's declared `fact_refs` (exact match or explicitly documented display-rounding rule), and every `fact_key` must exist. Any mismatch marks `grounding_status = FAILED` (persisted for audit, **never** eligible for `VALIDATED` or executive publication).
  - **Option B — Free-form narrative relying on human review or LLM-as-judge alone.** Fails FR-REP-07 mechanical verification; fluent errors slip past review.
- **Recommendation:** **Option A.** Human review still validates tone, clarity, emphasis, and completeness; the verifier eliminates invented/altered numbers deterministically.
- **Approval:** Inherits D-07.
- **Status:** **✅ Approved** (Batch 2, 2026-12-18).

#### Nested decision D-07.2 — M4 Anomaly Signal Context and Executive Publication Gate

- **Inherits:** D-07, M4 Stage 7 readiness boundary (`stage_7_verification.md` §4), PRD FR-REP-08, FR-HUM-07, ADR-013.
- **Question:** Should report narratives incorporate M4's `sourcing.anomaly_signals`, and how does narrative validation gate `monthly_executive_summary` publication?
- **Recommended design:**
  1. **M4 signal context (read-only, separate section):** Query `sourcing.anomaly_signals` (via Sourcing's `AnomalyReadStore`) filtered to the report's covered month(s), `suppressed = false`, and `supplier_id` (when `on_demand`). Place results in a distinct `anomaly_context` block of the fact sheet labeled `detection_method = "deterministic"` and `ml_model_active = false`. Never merge anomaly signals into `kpi_snapshot`. If no signals exist for the period, explicitly record `anomaly_context_status = "unavailable"` so the narrative states absence rather than claiming zero anomalies.
  2. **Executive publication gate:** In `PublicationService.validate_executive_report()`, if **any** narrative exists for the executive report, block transitioning `report_runs` to `VALIDATED` or `PUBLISHED` unless the chosen/latest narrative has `grounding_status = PASSED` **and** `review_status = VALIDATED`. Executive reports **without** any narrative continue to validate as pure deterministic M3 reports (no hard dependency on LLM availability). Enforce `DRAFT → VALIDATED → PUBLISHED` (disallowing direct `DRAFT → PUBLISHED` skip) whenever a narrative is attached.
  3. **Non-executive reports:** Because M3 auto-publishes `daily_operational_digest`, `weekly_supplier_performance`, and `on_demand` before any narrative exists, their narratives maintain an independent `DRAFT → VALIDATED | REJECTED` badge, always carry `ai_generated = true`, and are hidden from `executive_viewer` until `VALIDATED` (matching `_hidden_draft()`).
- **Approval:** **Yes — independent approval required** (modifies `PublicationService` executive validation semantics and wires M4→M5 consumption).
- **Status:** **✅ Approved** (Batch 2, 2026-12-18).

---

### D-08 — Human-Review RBAC (`sourcing.approve`), Audit Trail, and Visibility

#### Question

Which permission gates human approval of consequential AI assessments and executive report narratives, who holds it, and how are review records audited and exposed?

#### Context

PRD §4.3 and `blueprint.md` §8 specify `sourcing.approve`, and PRD FR-HUM-01–07 / INV-012 / INV-016 mandate server-side role-based enforcement, actor/timestamp/outcome/evidence persistence, and prohibiting email notifications from acting as approvals. Currently `src/app/core/security/permissions.py` and `sourcing/manifest.yaml` declare only `sourcing.read`, `sourcing.ingest`, `sourcing.report`, `sourcing.manage` (no `sourcing.approve`), and `POST /api/v1/sourcing/reports/{id}/validate` enforces `sourcing.manage`.

#### Governing requirements / invariants

- PRD §4.3, FR-HUM-01–07, NFR-SEC-01/02/07, NFR-DAT-03.
- INV-012 (consequential actions require appropriate human authority; platform approvals ≠ ERP/financial approvals).
- INV-014 (traceable actor, timestamp, correlation ID, outcome, evidence).
- INV-016 (security enforced at execution boundaries, never via prompts or client-supplied actor fields).

#### Options

- **Option A — Introduce `sourcing.approve` (least-privilege grant to `operations_manager` only).**
  - Add `SourcingPermission.APPROVE = "sourcing.approve"` in `core/security/permissions.py` and `sourcing/manifest.yaml` (bump manifest/module version `0.4.0 → 0.5.0` and add capability `ai_intelligence`).
  - Grant `sourcing.approve` **only** to `CanonicalRole.OPERATIONS_MANAGER`. Explicitly **deny** `operations_analyst`, `executive_viewer`, `platform_admin`, and `integration_service` (service accounts and platform operators must not approve business AI outputs!).
  - Require `sourcing.approve` on:
    - `POST /api/v1/sourcing/messages/{message_id}/assessments/{assessment_id}/review` (actions: `APPROVED`, `REJECTED`, `CORRECTED` with notes & optional corrected values — never mutating curated ERP entities).
    - `POST /api/v1/sourcing/reports/{report_id}/narratives/{narrative_id}/review` (actions: `VALIDATED`, `REJECTED`).
  - Keep existing `POST /api/v1/sourcing/reports/{id}/validate` on `sourcing.manage` for M3 narrative-free backward compatibility, **and** require `sourcing.approve` as well if the report has an attached narrative (or migrate that endpoint cleanly if tests are updated in `004`).
  - Visibility (`NFR-DAT-03`): `executive_viewer` (`sourcing.read` only) **cannot** read raw supplier messages, unreviewed/rejected AI assessments, or `DRAFT`/`REJECTED`/`GROUNDING_FAILED` narratives — sees only `VALIDATED` executive narratives (mirroring `_hidden_draft()`).
  - Derive `reviewed_by` strictly from `identity.subject`; record `reviewed_at` server-side (`now()`), `review_correlation_id`, `review_notes`, and before/after snapshot on `CORRECTED`.
- **Option B — Reuse `sourcing.manage` for all approvals.** Avoids manifest/permission changes, but leaves the documented PRD §4.3 / Blueprint §8 mismatch unresolved and conflates operational management with approval delegation.

#### Trade-offs

Option A matches PRD §4.3 cleanly, enforces least privilege (`platform_admin` and `integration_service` cannot self-approve), keeps zero breaking changes to M3 callers, and prepares M6 directly without building M6 approval-workflow orchestration.

#### Recommendation

**Option A.**

#### Approval

Yes — Human Project Owner / Security authority (modifies RBAC permission catalog and `sourcing/manifest.yaml`).

#### Decision status

**✅ Approved** (Batch 2, 2026-12-18).

#### Consequences

- `sourcing/manifest.yaml` and `permissions.py` stay synchronized (`0.5.0`, capability `ai_intelligence`, permission `sourcing.approve`).
- Tests verify both allowed (`operations_manager`) and denied (`operations_analyst`, `executive_viewer`, `platform_admin`, `integration_service`) access paths independently of model behavior.
- Automated emails, webhooks, or LLM output can never call or substitute for human approval (`FR-HUM-05`).

---

### D-09 — Untrusted Input, Prompt-Injection, and Log-Redaction Controls

> **No approval required — only one viable option exists under the applicable constraints.**

#### Question

What security controls must govern untrusted supplier communications, LLM prompts/outputs, credentials, and application logging in M5?

#### Context

Supplier messages and any text retrieved from external sources are untrusted. Verified audit found `src/app/core/logging/filters.py:18–36` redacts credentials/tokens/API keys, but does **not** include prompt, message-body, or completion field names.

#### Governing requirements / invariants

- INV-013 (external content and model output are untrusted; never redefine policy, permissions, tool authority, or rules).
- INV-016 (security enforced at execution boundaries).
- PRD FR-AI-06, NFR-SEC-03, NFR-SEC-06, NFR-OBS-04, NFR-DAT-03.

#### Options

No materially viable alternative exists. All controls below are mandatory under INV-013, INV-016, FR-AI-06, and NFR-SEC-03/06/NFR-OBS-04.

#### Recommendation (mandatory baseline controls)

1. **Strict instruction/data separation:** Static system instructions never interpolate untrusted message text; message subject/body pass in a delimited data block explicitly framed as untrusted data.
2. **Zero tool/action authority:** M5 LLM calls have no tool calling, no SQL execution, no code execution, no URL fetching, and no outbound API actions.
3. **Input bounds & sanitization:** Enforce `max_input_chars` before every provider call; reject/flag oversized messages explicitly rather than silently truncating numbers or clauses.
4. **Data minimization:** Send only fields strictly required for the task (no secrets, auth tokens, internal DB credentials, or unrelated supplier records).
5. **Log & error redaction (verified gap fix):** Extend `SENSITIVE_FIELD_NAMES` in `src/app/core/logging/filters.py` (e.g., `prompt`, `systemprompt`, `completion`, `rawmessage`, `messagebody`, `suppliermessage`, `responsetext`, `rawresponse`, `llmoutput`) as defense in depth, **and** require callers to log metadata only (`execution_id`, `message_id`, `model_id`, token counts, latency, error code) — never raw prompts, message bodies, completions, or provider API keys in logs, exceptions, or API errors.
6. **Adversarial testing:** Dedicated prompt-injection fixtures in `002` / `003` verifying injected instructions cannot alter schema/policy, suppress review routing, force `LOW` urgency/approved state, inject fabricated KPI numbers, or leak system prompt text into operational fields.

#### Approval

No approval required — only one viable option exists under the applicable constraints.

#### Decision status

**✅ Approved (fixed constraint)** (Batch 2, 2026-12-18).

#### Consequences

- `core/logging/filters.py` is updated in `001` with regression tests.
- All prompt-injection tests execute deterministically in CI and against the live qualified model in `005`.

---

### D-10 — AI Quality Evaluation Framework, Release Thresholds, and CI Boundary

#### Question

How are M5's classification, extraction, entity resolution, injection resistance, and narrative grounding evaluated, what acceptance thresholds govern M5 sign-off, and what runs in CI vs. offline?

#### Context

`evaluation/llm/` currently contains only `.gitkeep`. CI has no LLM API keys and must remain reproducible. PRD FR-AI-09/10 and §10.3 define the required metrics (`Macro-F1`, per-class precision/recall, field-level exact match and F1, report correction rate) but specify **no** numeric pass/fail thresholds.

#### Governing requirements / invariants

- Roadmap M5 exit criteria #1, #2, #4, #6.
- PRD FR-AI-09, FR-AI-10, §10.3.
- Product Charter §6 (Priority 3–4 indicators), §8-E.
- INV-011 (evaluation criteria required for AI integrations), INV-017 (minimal evaluation tooling).

#### Options

- **Option A — Freeze working release thresholds upfront (ratified in Batch 3).** Build offline runner `evaluation/llm/evaluate_ai.py` (mirroring M4's `evaluation/ml/evaluate_anomalies.py`) run against the held-out `002` split with the D-02 qualified provider, reporting:
  - Schema validity after validation boundary: **100%** (hard gate — invalid outputs rejected, never accepted).
  - Classification `Macro-F1` (held-out synthetic split): **≥ 0.85** working target (with per-class P&R and confusion matrix reported; review recall on consequential intents highlighted).
  - Extraction field-level exact match / F1 (after deterministic normalization): **≥ 0.90** for document references (`PO`/`QTN`/`REQ`/`DLV`), **≥ 0.85** for dates/quantities/prices.
  - Entity-resolution accuracy (given gold extracted refs): **100%** deterministic parity (unit-verified).
  - Narrative unsupported numeric-claim rate passing verifier: **0%** (hard gate — any mismatch marked `GROUNDING_FAILED`).
  - Adversarial prompt-injection bypass rate (policy/authority/review-gate bypass): **0%** (hard gate).
  - Plus observational metrics (no hard gate yet): review-routing rate, p50/p95 latency, USD cost per 1,000 messages, and segment breakdowns.
  - **CI boundary:** `.github/workflows/ci.yml` executes **only** deterministic fake/recorded-adapter tests (contract, validation, entity resolution, grounding verifier, RBAC, idempotency, redaction, injection guards) — never live LLM API calls.
- **Option B — Unresolved: calibrate thresholds after first live `002` dev-split baseline, then freeze before Stage 6.** Run the harness on dev first to observe real baseline error modes, then have the Business/Project Owner ratify exact held-out gates (keeping the hard safety gates — 100% schema validation, 0% unsupported numbers passing verifier, 0% injection bypass — non-negotiable).

#### Trade-offs

Option A sets clear expectations immediately, though arbitrary synthetic targets (e.g., 0.85 vs. 0.80) risk either premature tweaking or false confidence on templated data. Option B avoids guessing difficulty before seeing real model behavior on the corpus, while keeping safety gates hard and preventing repeated tuning on the held-out split.

#### Recommendation

**Option A** as provisional working gates (hard safety gates locked at 100% / 0%; quality targets `0.85`/`0.90` explicitly labeled *synthetic reference targets — not production guarantees*), **or Option B** if the owner prefers measuring the dev baseline first before ratifying numeric F1 targets. If a candidate fails any gate on the held-out split, document the failure and route affected classes to mandatory human review or revise prompt/model — **never** silently lower a threshold.

#### Approval

Yes — Human Project Owner / Business Owner (thresholds are business quality gates).

#### Decision status

**✅ Approved** (Batch 3, 2026-12-18).

#### Consequences

- Evaluation reports preserve run ID, timestamp, dataset/manifest hash, split ID, provider/model ID, `prompt_version`, `schema_version`, pricing version, all metrics, failure examples, and synthetic-data limitations (zero raw sensitive content).
- CI remains secret-free, fast, and deterministic.

---

#### Nested decision D-10.1 — Evaluation Artifact Storage (Committed JSON/MD vs. MLflow)

- **Inherits:** D-10, INV-017 (minimal tooling; no unnecessary cross-extra dependencies).
- **Question:** Should M5 log LLM evaluation runs to M4's local MLflow store (`ml` extra) or commit lightweight JSON/Markdown summary reports in `evaluation/llm/reports/`?
- **Context:** M4's `mlflow` sits in the `ml` extra alongside `torch`, `transformers`, `xgboost`, and `scikit-learn` (`pyproject.toml:39–48`), and its local file store is Git-ignored development evidence (not portable across reviewers).
- **Recommendation:** **Committed lightweight JSON + Markdown summary reports** in `evaluation/llm/reports/` (metrics, hashes, versions, aggregate failure counts, limitations — synthetic only, no raw prompts/messages if ever adapted to real data). Do **not** couple M5 LLM evaluation to the `ml` extra or MLflow.
- **Approval:** Inherits D-10.
- **Status:** **✅ Approved** (Batch 3, 2026-12-18).

---

## 7. What Happens After Approval

1. **Batch 1 approved (`D-01`–`D-04`):**
   - Approved decisions become implementation constraints for `001-llm-gateway` and `002-communication-corpus`.
   - Draft lean SDD specs (`spec.md` → approval → `plan.md` → `tasks.md`) for `001` and `002`.
   - Implement `001`'s provider-neutral core contract/fake adapter and `002`'s deterministic synthetic corpus first.
   - If `D-02` Option D is approved, execute the time-boxed qualification probe on `002`'s dev split, publish the evidence note, and obtain ratification of the winning provider + `D-02.1` transport before implementing the single live adapter.
2. **Batch 2 approved (`D-05`–`D-09`):**
   - Draft lean SDD specs for `003-communication-intelligence` and `004-report-narratives` (referencing `sourcing.approve`, migrations `0011` and `0012`, exact entity resolution, composite review routing, grounding verifier, and M4 anomaly context).
   - Implementation proceeds only after each feature's SDD/execution gate is approved.
3. **Batch 3 approved (`D-10`):**
   - Draft lean SDD spec for `005-llm-evaluation` and run held-out evaluation against the qualified provider.
4. **ADR consolidation:** No new ADR is automatically required if M5 executes inside ADR-008, ADR-009, ADR-012, and ADR-013. Create a new ADR only if an approved choice is meaningfully costly to reverse with non-obvious trade-offs (for example, choosing a specific non-trivial provider contract or deviating from ADR-008/ADR-009). At phase close, reconcile ADR-008, `system_design.md` (including the M4 doc-drift items listed in §2), and `blueprint.md` §13 timeline labels.
5. **Change control:** Any material deviation during implementation (e.g., failing qualification, needing a second provider, discovering `report_runs` changes are needed, processing real supplier data, or adding M6 exception tables) returns to the decision process before proceeding.

*Decision approval authorizes the design direction; it does not by itself authorize coding outside the approved SDD/execution-plan stage gates.*

---

## 8. Post-Implementation Review & Remediation

Completed independently at phase close, before sign-off. Records evidence of what was actually built, not what was originally intended.

| Item | Expectation | Actual | Finding | Severity | Remediation | Status |
|---|---|---|---|---|---|---|
| 1. Core LLM gateway neutrality | `src/app/core/llm/` has zero Sourcing imports; no LangChain/LangGraph in runtime; 1 qualified provider adapter (D-01, D-02, INV-003, INV-017) | — | Pending | — | — | **Pending** |
| 2. Execution & cost metadata | `platform.llm_executions` (`0010`) records model, versions, tokens, cost, latency, outcome, error, correlation; zero raw prompts/secrets (D-01.1, NFR-OBS-03/04) | — | Pending | — | — | **Pending** |
| 3. Async execution boundary | Zero inline LLM calls in FastAPI; API cannot import adapters; jobs bounded under 300 s lease (D-03, D-01.2, INV-008) | — | Pending | — | — | **Pending** |
| 4. Synthetic corpus & split hygiene | Deterministic generator + manifest; `data_origin=synthetic`; dev/eval zero overlap; adversarial injection cases present (D-04, NFR-DAT-05) | — | Pending | — | — | **Pending** |
| 5. Raw vs. AI vs. ERP separation | Immutable `supplier_messages`, versioned `message_ai_assessments` (`0011`); zero mutations to curated ERP tables; no M6 exception tables (D-05, FR-AI-07, INV-006) | — | Pending | — | — | **Pending** |
| 6. Schema, exact resolution & routing | Strict Pydantic validation; exact deterministic resolution; verbatim evidence spans; composite review routing; no `JobStatus.NEEDS_REVIEW` misuse (D-06, INV-010, INV-011) | — | Pending | — | — | **Pending** |
| 7. `report_runs` immutability & narratives | `report_narratives` (`0012`) decoupled; `report_runs` constraint/trigger and M3 `v_report_runs` untouched; deterministic reports survive LLM outage (D-07, INV-015) | — | Pending | — | — | **Pending** |
| 8. Grounding & executive gate | Verifier rejects invented/altered KPIs (0% bypass); M4 signal context separated and labeled deterministic; executive validation blocks unvalidated/failed narratives (D-07.1, D-07.2, FR-REP-07/08) | — | Pending | — | — | **Pending** |
| 9. Human authority & RBAC | `sourcing.approve` granted only to `operations_manager`; allowed/denied tests pass; `executive_viewer` cannot see drafts/raw comms; audit actor from token only (D-08, INV-012, INV-016) | — | Pending | — | — | **Pending** |
| 10. Untrusted input & redaction | `filters.py` updated; zero raw prompts/bodies/keys in logs/errors; zero tool authority; injection fixtures pass 0% bypass (D-09, INV-013, FR-AI-06) | — | Pending | — | — | **Pending** |
| 11. Evaluation & quality gates | `evaluation/llm/reports/` committed with metrics, limitations, synthetic caveat; Ruff, Mypy strict, Pytest (PG 16, fake adapter only) pass (D-10, FR-AI-09/10) | — | Pending | — | — | **Pending** |
| 12. Doc reconciliation & M6 boundary | `system_design.md` (ADR-008 + M4 drift), `blueprint.md` timeline, and `implementation_roadmap.md` updated; no M6/n8n/exception workflow leaked | — | Pending | — | — | **Pending** |

---

## 9. Phase Closure

M5 tracks four distinct lifecycle states — never treat them as interchangeable:

| State | Meaning | Required evidence |
|---|---|---|
| **Decided** | All approval-required Batch 1–3 decisions (including D-02 post-qualification ratification) have a final status (`Approved` / `Rejected` / `Superseded`) | Updated §5–§6 decision statuses + qualification record |
| **Implemented** | Approved `001`–`005` SDD tasks, migrations `0010`–`0012`, tests, and offline evaluation runner are built within approved scope | Merged/reviewed diffs, migration files, feature checklists |
| **Verified** | Automated quality gates (Ruff, Mypy strict, full PG 16 Pytest suite with fake adapter), offline held-out evaluation report, security/injection/RBAC/idempotency tests, and PIR (§8) are complete with all material findings dispositioned | Stage verification records, committed eval report, completed §8 PIR |
| **Signed Off** | Human Project Owner confirms all six M5 exit criteria (§1), accepts documented synthetic-data and operational limitations, reconciles ADRs/`system_design.md`/`implementation_roadmap.md`, and authorizes M6 entry conditions | Recorded sign-off with date and accepted residual risks |

M5 **cannot close** while any hard safety gate fails (invalid structured output accepted, unsupported numeric claim passing grounding verifier, prompt-injection bypass, unauthorized approval path, or raw prompt/secret exposure in logs).
