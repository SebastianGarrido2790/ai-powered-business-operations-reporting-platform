# System Design & Architecture Decision Records
## Business Operations Platform Foundation (BOPF)
### Initial Business Module: Sourcing Operations Intelligence

| Property | Value |
|---|---|
| Document type | System Design & Architecture Decision Records |
| Product | Business Operations Platform Foundation |
| Initial module | Sourcing Operations Intelligence |
| Version | 2.1 |
| Status | Accepted — M0–M4 signed off; M5–M7 design targets |
| Architecture style | Domain-oriented modular monolith with independent workers |
| Deployment model | Single-enterprise |
| Last reconciled | 2026-12-18 (M4 Stage 7 sign-off — `reports/docs/phases/m4/verification/stage_7_verification.md`) |
| Companion document | `reports/docs/architecture/blueprint.md` — pre-implementation baseline |

---

## 1. Current Implementation Status

M0–M4 milestone gates are closed with all exit criteria satisfied and project-owner sign-off recorded. M5–M7 remain design targets.

| Area | M0–M4 realized and verified state |
|---|---|
| **API** | FastAPI; public `GET /health`; protected platform routes (`/health`, `/readiness`, `/modules`, `/modules/{id}/health`, `/jobs`); Sourcing mounted at `/api/v1/sourcing` with BI/reporting routes plus M4 anomaly-detection submission and paginated signal reads |
| **Platform Core** | `bootstrap_platform()` composes config, engine, registry, and job store for API and worker; subpackages: `config/`, `connection/`, `correlation/`, `health/`, `logging/`, `persistence/`, `registry/`, `reporting/`, `security/`; `core/reporting/` contract imports no Sourcing code (enforced by test) |
| **Persistence** | Migrations `0001`–`0009`; M4 adds Sourcing-owned `sourcing.anomaly_signals` and `analytics_sourcing.v_anomaly_signals`; the view exposes a stable derived contract and is the only anomaly object readable by `bopf_bi_reader` |
| **Worker** | Independent process (`python -m app.workers.runner`); `FOR UPDATE SKIP LOCKED`; bounded retries (30s → 120s → 480s); stale-lease recovery (`sweeper.py`); M3 analytics/report handlers and M4 `sourcing.anomaly_detection` handler execute asynchronously |
| **Security** | Provider-neutral token validation; authenticated identity; centralized role-to-permission mapping; route-level enforcement; `bopf_bi_reader` denied base tables, `sourcing`, `platform`, and all writes, with read access only to approved analytical views |
| **Observability** | Structured JSON logging (`structlog`); correlation across API → worker → analytics → report and anomaly detection; liveness / readiness / platform-health / module-health distinct semantics |
| **Local environment** | Docker Compose: `api`, `worker`, `db` (PostgreSQL 16) |
| **CI** | GitHub Actions: `uv lock --check`, Ruff format/check, Mypy, Pytest against PostgreSQL 16 service container; M4 local full suite: 1720 passed, 1 deselected, 94.24% coverage |
| **Quality tooling** | Ruff, Mypy, Pytest in `pyproject.toml`; `uv.lock` |
| **Not implemented** | Operational ML inference or model signals · DVC · LLM narrative · n8n · PDF engine · object storage · broker · exception-workflow tables · production identity provider · Power BI Service refresh schedule |

### Repository structure (M3 realized)

```
├── src/app/
│   ├── main.py                  # create_app(), public liveness
│   ├── api/v1/platform/         # health · readiness · modules · jobs
│   ├── core/
│   │   ├── bootstrap.py         # shared API/worker composition
│   │   ├── config/              # validated settings
│   │   ├── connection/          # engine factory, connectivity probe
│   │   ├── correlation/         # context var, middleware
│   │   ├── errors.py            # uniform API error handling
│   │   ├── health/              # dependency and registry probes
│   │   ├── logging/             # structlog, JSON emission, redaction
│   │   ├── persistence/         # job store, state machine, models, registration store
│   │   ├── registry/            # manifest, contract, registry, lifecycle
│   │   ├── reporting/           # neutral report types, snapshot, lifecycle (no Sourcing imports)
│   │   └── security/            # token validator, roles, permissions, enforcement
│   ├── modules/sourcing/
│   │   ├── manifest.yaml
│   │   ├── module.py            # typed contract
│   │   ├── router.py            # /api/v1/sourcing routes
│   │   ├── api/                 # domain endpoint schemas
│   │   ├── domain/              # entities, value objects, policies
│   │   ├── application/         # services, commands, queries
│   │   ├── infrastructure/      # repositories, connectors, stores
│   │   ├── analytics/           # read-model refresh
│   │   ├── kpi/                 # KPI catalog and formulas
│   │   └── reporting/           # report generation, validation
│   └── workers/                 # runner, dispatcher, sweeper
├── database/migrations/versions/
│   ├── 0001_platform_schema.py
│   ├── 0002_platform_jobs_and_metadata.py
│   ├── 0003_sourcing_ingestion.py
│   ├── 0004_sourcing_curated_entities.py
│   ├── 0005_sourcing_connector_runs.py
│   ├── 0006_analytics_sourcing_schema.py
│   ├── 0007_sourcing_reports.py
│   └── 0008_report_validation_correlation.py
├── powerbi/sourcing/            # .pbip, TMDL model, PBIR pages, contract.yaml
├── tests/                       # 1137 tests (M3)
├── infrastructure/docker/
├── workflows/n8n/
└── evaluation/                  # LLM and ML evaluation scaffolding
```

Directories are created when their feature is implemented, not in advance.

---

## 2. Architecture Decision Records

### ADR-001 — Modular Monolith

**Status:** Accepted

**Context.** BOPF serves one enterprise initially. Microservices add distributed deployment, communication, and observability overhead without demonstrated need.

**Decision.** Domain-oriented modular monolith. Boundaries enforced in code, database schemas, and interfaces — not only directory organization.

**Alternatives.** Microservices · traditional monolith without enforced boundaries.

**Consequences.** Simpler deployment and debugging. Shared infrastructure reused. Future service extraction remains possible if justified; individual modules cannot be independently deployed today.

**M0–M3 status.** Fully realized: one API deployable, one independent worker process, PostgreSQL. Worker does not import the API application. M2 Sourcing ingestion and M3 analytics/reporting exercised the boundary without introducing a service split.

---

### ADR-002 — Domain-Oriented Business Modules

**Status:** Accepted

**Context.** Future domains (Finance, Inventory, Logistics) must reuse the platform without coupling to Sourcing.

**Decision.** Each module owns its domain entities, business rules, APIs, analytical definitions, and schema. Cross-module interactions require explicit contracts.

**Alternatives.** Shared business domain · functional packages by technical layer · independent services per domain.

**Consequences.** Clear ownership. Shared capabilities stay in Platform Core. Cross-module foreign keys are not the default; use explicit contracts.

**M0–M4 status.** Sourcing owns manifest, contract, router, permissions, schema (`sourcing`), KPI catalog (`kpi/`), analytics refresh (`analytics/`), report generation (`reporting/`), and anomaly classification/persistence (`anomaly/`, `anomaly_runtime/`). Platform Core remains domain-neutral; the neutral `core/reporting/` contract has zero Sourcing imports, enforced by `tests/test_core_reporting.py`.

---

### ADR-003 — PostgreSQL as Primary Application Database

**Status:** Accepted

**Context.** The platform needs transactional persistence for domain records, jobs, audit, events, and analytical read models.

**Decision.** PostgreSQL with schema-level domain separation: `platform`, `sourcing`, `analytics_sourcing`. n8n uses a separate database and credentials. MLflow tracking store, if introduced, has a clearly separate ownership boundary.

**Alternatives.** Multiple database technologies · separate servers per module · NoSQL-first.

**Consequences.** Reduced infrastructure complexity. Transactional consistency. Scaling decisions deferred until workload evidence exists.

**M0–M4 status.** All three schemas realized (migrations `0001`–`0009`). PostgreSQL remains authoritative for curated entities and anomaly signals; `analytics_sourcing` is derived and read-only. Migration `0009` adds the anomaly signal table and its explicit-column BI view. Migrations remain operator-invoked Alembic; no startup DDL.

---

### ADR-004 — n8n for External Workflow Orchestration

**Status:** Accepted

**Context.** Scheduled reporting, notifications, and external integrations should not embed in domain business logic.

**Decision.** n8n as the external orchestration layer. Business operations exposed through application APIs and approved events only.

**Alternatives.** All workflows in Python · custom orchestration engine · distributed workflow platform.

**Consequences.** n8n execution history is not the authoritative business audit ledger. Direct business-table writes by n8n are prohibited. Queue mode not adopted until throughput or availability justifies it.

**M0–M3 status.** Not yet implemented.

---

### ADR-005 — Independent Python Worker Process

**Status:** Accepted

**Context.** Data ingestion, ML inference, and report generation exceed acceptable API request durations.

**Decision.** Independent worker processes claim durable jobs from PostgreSQL and execute them outside the API lifecycle.

**Alternatives.** Synchronous FastAPI processing · background tasks tied to API process lifetime · dedicated external job platform.

**Consequences.** API responsiveness independent of long-running processing. Workers scale separately. Job state and recovery must be explicit.

**M0–M4 status.** Worker realized at M1: `FOR UPDATE SKIP LOCKED`, bounded retries, sweeper. M2 added `sourcing.ingestion`; M3 added `sourcing.analytics_refresh` and `sourcing.report_generation`; M4 added `sourcing.anomaly_detection`. Stage 6 submitted detection through the API, ran the registered worker, reconciled persisted output, and verified replay and restoration after the one-time falsification.

---

### ADR-006 — Transactional Outbox for Event Publication

**Status:** Accepted

**Context.** Updating domain state and publishing an event separately risks inconsistent outcomes.

**Decision.** Business state changes and corresponding outbox events written in the same database transaction. Independent dispatcher delivers events at-least-once. Consumers must be idempotent.

**Alternatives.** Direct event publication inside transactions · database polling by external systems · distributed broker from the beginning.

**Consequences.** At-least-once delivery must be expected. Event retention and outbox cleanup must be managed.

**M0–M3 status.** Not yet implemented.

---

### ADR-007 — Explicit Module Registry

**Status:** Accepted

**Context.** The platform must register business modules without allowing unrestricted dynamic code loading.

**Decision.** Explicit allowlist with validated manifests and typed module contracts. Only listed modules may be activated.

**Alternatives.** Automatic package discovery · plugin loading from arbitrary paths · hardcoded routing without lifecycle.

**Consequences.** Controlled activation. Predictable startup. New modules require explicit registration.

**M0–M3 status.** Both API and worker initialize through `bootstrap_platform()`, which registers only the code-defined allowlist and rejects incompatible or invalid manifests. Durable `platform.module_registrations` implemented and tested; runtime wiring is accepted limitation S8-F1 (deferred to M2 with owner approval 2026-11-13). M2 extended the contract additively with `register_job_handlers(dispatcher)` and `on_startup(app)`.

---

### ADR-008 — Provider-Independent LLM Integration

**Status:** Accepted

**Context.** The platform should not embed provider-specific logic throughout business modules.

**Decision.** Controlled LLM provider interface with one initial provider. The interface handles model configuration, structured outputs, timeouts, usage tracking, and execution metadata.

**Alternatives.** Direct provider calls throughout the application · multi-provider routing from the beginning.

**Consequences.** Easier provider replacement. Some provider-specific features require explicit adapter support. Multi-provider failover remains future capability.

**M0–M3 status.** Not yet implemented.

---

### ADR-009 — Deterministic Business Decisions

**Status:** Accepted

**Context.** LLMs and ML produce probabilistic outputs. Permissions, calculations, thresholds, and approvals require predictable, auditable behavior.

**Decision.** AI provides interpretation and explanation. Deterministic code and authorized humans govern consequential outcomes. LLM output must not directly authorize actions or bypass review requirements.

**Alternatives.** LLM-controlled business workflows · fully autonomous AI approval · fully deterministic processing with no AI.

**Consequences.** Improved auditability. Clear boundary between suggestions and business facts. Human review required for designated operations.

**M0–M4 status.** M2 validation and reconciliation, M3 KPI calculations, and M4 anomaly baselines remain deterministic. Stage 4's Isolation Forest candidate did not clear the approved improvement threshold for any use case. No ML output affects operational signals, thresholds, permissions, or publication decisions; no ML inference path is deployed.

---

### ADR-010 — Curated Analytical Read Models

**Status:** Accepted

**Context.** Operational schemas optimize for transactions; dashboards require aggregated, consistent representations.

**Decision.** `analytics_sourcing` schema holds curated read models. Power BI consumes them through read-only access. KPI definitions and calculations remain in the Sourcing domain.

**Alternatives.** Direct Power BI access to operational tables · Power BI as KPI source · dedicated warehouse from the beginning.

**Consequences.** Controlled reporting contracts. Read models must be refreshed consistently. A dedicated warehouse is introduced when data volume or analytical needs justify it.

**M0–M4 status.** M3 analytical read models remain derived; M4 adds `analytics_sourcing.v_anomaly_signals`, a view over the Sourcing-owned signal table. Stage 3 and Stage 6 verify the view and `bopf_bi_reader` view-only isolation. Power BI continues to consume approved views only.

---

### ADR-011 — Single-Enterprise Initial Deployment

**Status:** Accepted

**Context.** The initial product is a single-enterprise reference scenario. Multi-tenancy adds isolation, identity, and operational complexity without a concrete need.

**Decision.** One enterprise environment. Do not implement multi-tenancy until a concrete requirement exists.

**Alternatives.** Multi-tenant from the beginning · independent deployment per module · shared multi-customer infrastructure.

**Consequences.** Reduced complexity. Multi-tenancy will require a deliberate architectural decision if the product evolves.

**M0–M3 status.** All identities, roles, permissions, and jobs operate in a single-enterprise context. No tenant identifier introduced.

---

### ADR-012 — Infrastructure Expansion by Evidence

**Status:** Accepted

**Context.** Premature infrastructure adds cost, operational burden, and additional failure modes. The initial workload does not establish a need for Redis, Kafka, Kubernetes, or a dedicated warehouse.

**Decision.** Start with the simplest infrastructure that satisfies requirements. Expand only when measured constraints or new requirements justify it.

**Consequences.** Faster initial delivery. Lower complexity. Infrastructure decisions revisited as evidence accumulates. Simplicity must not compromise security, reliability, or data integrity.

**M0–M4 status.** Runtime remains API + worker + PostgreSQL. ML evaluation and MLflow tracking are offline engineering tools; `mlflow` is in the optional `ml` extra only. DVC, remote tracking, a broker, Redis, warehouse, Kubernetes, and n8n were not introduced.

---

### ADR-013 — Human Validation for Consequential AI Outputs

**Status:** Accepted

**Context.** AI-generated outputs may be structurally valid but factually incorrect. Supplier communication processing and reports can influence business decisions.

**Decision.** Human validation required for: creation or update of business records, exception severity changes, external communications, executive reporting, and low-confidence classification. Validation is enforced by application policy, not left to the LLM.

**Alternatives.** Fully autonomous processing · human approval of every AI output · confidence-based automatic approval.

**Consequences.** Human workload concentrated on consequential cases. The platform must distinguish generated, validated, and approved information. Review thresholds require business validation.

**M0–M4 status.** Report `DRAFT`→`VALIDATED`→`PUBLISHED` lifecycle remains enforced. M4 candidate model output is evaluation-only and cannot trigger business actions; no LLM narrative or autonomous exception workflow is implemented.

---

### ADR-014 — DVC and MLflow Introduced Conditionally

**Status:** Accepted — conditional (M4-D06, Batch 3, 2026-12-14)

**Context.** Predictive analytics requires reproducible datasets, pipeline execution, experiment comparison, and model lifecycle management. These capabilities are not needed for the ingestion and operational foundation.

**Decision.** Introduce DVC when predictive modeling is implemented and dataset/pipeline reproducibility becomes a concrete requirement. MLflow for experiment tracking and model lifecycle where needed. Object storage (S3) for versioned datasets and model artifacts in production.

**Alternatives.** Introduce both tools during initial scaffolding · use Git for large datasets · custom experiment management.

**Consequences.** ML-specific complexity deferred until justified. DVC is not a platform-wide data store; it is introduced only in modules that require modeling. DVC does not manage operational transactions.

**M4 status.** The approved M4-D06 Option B was applied conditionally: canonical `params.yaml` supports offline evaluation and one local file-backed MLflow run records the approved results. MLflow is restricted to the optional `ml` extra and Git-ignored development storage. DVC was not initialized; no remote store, model registry, model artifact, runtime import, or operational ML integration was introduced. All three candidate outcomes were `DOES_NOT_CLEAR_THRESHOLD`, so deterministic baselines remain operational. See the M4 Stage 4 and Stage 5 verification records.

---

## 3. Open Implementation Notes

| ID | Description | Status |
|---|---|---|
| S8-F1 | Durable `platform.module_registrations` wiring into bootstrap not activated; in-memory store used at runtime | Accepted limitation; deferred to M2 with owner approval 2026-11-13 |
| M3-BI | Power BI Service scheduled refresh not configured | Deferred pending production deployment and licensing confirmation |
| M4 | Sourcing deterministic anomaly baselines, signal persistence/API/view, offline ML evaluation, and local MLflow tracking | Implemented, verified, and signed off 2026-12-18; candidate models did not clear the threshold; DVC and operational ML deferred |
| M5+ | LLM narrative · n8n orchestration · PDF engine · object storage · broker · exception-workflow tables | Design targets; no M5 capability is authorized by M4 readiness |
| AUTH | Production OIDC/OAuth2 provider not selected | Provider-neutral boundary in place; selection is M4+ or production-readiness scope |

---

## 4. Update Protocol

This document is the authoritative record of **what is implemented** and **why each architectural decision was made**.

- Update the Implementation Status table and the relevant ADR's status note whenever a milestone gate closes.
- Add a new ADR when a significant, hard-to-reverse decision is made with genuine alternatives evaluated.
- Do not create ADRs for routine implementation choices.
- Do not duplicate large sections of `blueprint.md` here; cross-reference it.
- Resolve discrepancies between this document and the codebase explicitly — do not silently reinterpret.

Reconciliation authority: Human Project Owner, with sign-off recorded in the relevant phase verification document under `reports/docs/phases/`.
