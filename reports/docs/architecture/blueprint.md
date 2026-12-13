# Architecture & Engineering Blueprint
## Business Operations Platform Foundation (BOPF)
### Initial Business Module: Sourcing Operations Intelligence

| Property | Value |
|---|---|
| Document type | Architecture & Engineering Blueprint |
| Product | Business Operations Platform Foundation |
| Initial module | Sourcing Operations Intelligence |
| Version | 2.0 |
| Status | Accepted — pre-implementation baseline |
| Upstream documents | Product Charter · User Story & Problem Framing · PRD |
| Companion document | `reports/docs/architecture/system_design.md` — Implementation status & ADRs |

---

## 1. System Architecture Overview

### Why these choices were made

BOPF must do two things at once: deliver a complete, operationally useful Sourcing module within a reasonable MVP scope, and establish a reusable foundation that future business modules can join without duplicating infrastructure or rewriting existing functionality.

That dual requirement shapes every decision below.

| Decision | Selected approach | Why |
|---|---|---|
| Application architecture | Modular monolith | Microservices impose distributed-systems overhead before the workload justifies it. A well-bounded monolith is simpler to deploy, debug, and evolve. |
| Business organization | Domain-oriented modules | Each business domain owns its entities, rules, and schema. This prevents Sourcing logic from leaking into the platform and makes adding Finance or Inventory a matter of extending, not rewriting. |
| Backend | FastAPI | Typed, async-native, generates OpenAPI contracts automatically, and integrates cleanly with the job/worker pattern. |
| Execution model | API + independent worker | Long-running work (ingestion, ML inference, reports) must not block HTTP requests. The API creates a durable job and returns immediately; the worker executes it independently. |
| Database | PostgreSQL | One ACID-compliant system handles transactions, job queuing, analytical read models, and audit — without introducing additional infrastructure. Schema-level separation enforces domain ownership. |
| Workflow orchestration | n8n | Scheduled triggers, notifications, and external integrations belong outside application code. n8n coordinates without owning business logic or state. |
| Business Intelligence | Power BI | Consumes curated read models through a read-only role. KPI definitions and calculations stay in the Sourcing domain; Power BI is a presentation layer only. |
| ML execution | Python / Scikit-learn | Statistical anomaly detection; introduced only after a deterministic baseline is established and data volume justifies it. |
| Data & pipeline versioning | DVC (conditional) | Git cannot version large datasets or model artifacts. DVC is introduced only in modules that require predictive modeling. |
| Experiment tracking | MLflow (conditional) | Complements DVC for experiment comparison and model lifecycle management. Introduced alongside DVC. |
| Generative AI | Provider-independent LLM interface | One provider initially; the interface prevents lock-in without building multi-provider routing prematurely. |
| Infrastructure | Docker → AWS ECS Fargate | Local development is Docker Compose (API + worker + PostgreSQL). Production uses ECS Fargate with independently scalable API and worker tasks. |
| Deployment automation | GitHub Actions | CI/CD with quality gates before deployment. |
| Module registration | Explicit allowlist | Prevents uncontrolled dynamic imports. Only modules in the approved allowlist can be activated. |
| Inter-module integration | Versioned contracts + domain events | Modules may not import each other's internals. Cross-domain communication goes through typed contracts and the transactional outbox. |
| Initial tenancy | Single enterprise | Multi-tenancy adds data-isolation, identity, and configuration complexity before a concrete need exists. |

**Governing principle:** implement a reusable abstraction only when it has a defined responsibility and an identifiable consumer today. Extensibility is demonstrated through explicit contracts and boundaries, not speculative infrastructure.

---

## 2. Architecture Decisions Before Implementation

These are the load-bearing choices. They are recorded in full in `system_design.md` as ADRs 001–014. This section states the essential reasoning.

**Modular monolith over microservices (ADR-001).** The platform serves one enterprise initially. Independent service deployment would add network calls, distributed tracing, and separate deployment pipelines without adding capability. The monolith enforces its boundaries in code, database schemas, and interfaces — not through directory organization alone.

**Domain modules over shared business logic (ADR-002).** A future Finance module must not touch Sourcing tables. Each module owns its schema, its entities, and its rules. Platform Core owns only what every module shares: job execution, security, logging, and the registry.

**PostgreSQL as the only initial database (ADR-003).** One system covers transactions, the job queue, analytical read models, and audit. Redis, Kafka, and a dedicated warehouse are introduced only when measured constraints justify them.

**n8n for external orchestration (ADR-004).** Business calculations, approval authority, and authoritative state belong in the application. n8n triggers and coordinates; it never owns.

**Independent worker process (ADR-005).** The API must remain responsive regardless of ingestion or report-generation duration. Workers scale separately from the API.

**Transactional outbox (ADR-006).** A business record must not commit successfully while its corresponding event is silently lost. Both are written in the same transaction; delivery is at-least-once; consumers must be idempotent.

**Explicit module registry (ADR-007).** Automatic package discovery allows arbitrary code activation. The allowlist keeps startup predictable and auditable.

**Deterministic business decisions (ADR-009).** LLMs and ML models produce probabilistic outputs. Permissions, calculations, thresholds, and approvals require predictable, auditable behavior. AI provides interpretation and explanation; deterministic code and authorized humans govern consequences.

**Curated analytical read models (ADR-010).** Operational schemas are optimized for transactions. Power BI consumes `analytics_sourcing` views through a read-only role. KPI formulas remain in the Sourcing module.

**Infrastructure by evidence (ADR-012).** Kubernetes, Kafka, Redis, RAG, and multi-agent orchestration are introduced only when a measured workload constraint or approved requirement justifies them.

---

## 3. High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph EXT["External Business Systems"]
        ERP["ERP / CRM"]
        FILES["Excel / CSV"]
        MSG["Supplier Communications"]
    end

    subgraph BOPF["Business Operations Platform Foundation"]
        subgraph PLATFORM["Platform Core"]
            API["FastAPI Gateway"]
            REG["Module Registry"]
            SEC["Identity & Access"]
            JOB["Job Execution"]
            EVT["Event & Outbox"]
            OBS["Observability"]
        end

        subgraph MODULES["Business Domain Modules"]
            SRC["Sourcing Module"]
            FIN["Finance (future)"]
            INV["Inventory (future)"]
        end

        DB[("PostgreSQL\nplatform · sourcing · analytics_sourcing")]
        OBJ[("Object Storage\n(future)")]
    end

    subgraph INTEGRATION["Workflow & Integration"]
        N8N["n8n Orchestrator"]
    end

    subgraph INTELLIGENCE["Analytics & Intelligence"]
        BI["Power BI"]
        ML["ML Services (future)"]
        LLM["LLM Provider (future)"]
    end

    subgraph MLENG["ML Engineering (future)"]
        DVC["DVC — data & pipeline versioning"]
        MLF["MLflow — experiment tracking"]
    end

    ERP & FILES & MSG --> N8N
    N8N --> API
    API --> REG --> SRC
    SRC --> DB
    JOB --> DB
    EVT --> DB
    DB --> BI
    DB --> ML
    ML --> DVC --> MLF
    SEC -.-> API
    OBS -.-> JOB & EVT
```

Dotted lines represent shared platform services. n8n interacts through application APIs; it does not write to business tables.

---

## 4. Component Descriptions

### Platform Core

The shared foundation every module depends on. It owns application configuration, the module registry, job execution contracts, security enforcement, structured logging, correlation, and health probes. It must contain no business-domain logic.

### FastAPI Application

The HTTP interface. Authenticates and authorizes requests, validates payloads, exposes versioned platform and module APIs, creates durable jobs, and returns job identifiers. Never executes long-running processing synchronously.

### Python Workers

Independent processes that claim and execute jobs outside the API lifecycle. Each worker runs `FOR UPDATE SKIP LOCKED`, records attempts, applies bounded retries (30s → 120s → 480s), and recovers expired leases. Independently deployable and scalable.

### Sourcing Module

The first business domain. Owns supplier and procurement entities, domain validation, KPI definitions, analytical read-model refresh, report generation, and Sourcing-specific workflows. No other module imports its internals.

### PostgreSQL

Authoritative persistence for all application-owned structured data, organized by schema: `platform` (jobs, registry, metadata), `sourcing` (domain entities), `analytics_sourcing` (curated read models and reporting). Schema separation reinforced by restricted database roles.

### n8n

External workflow orchestration. Triggers scheduled work, delivers notifications, and coordinates cross-system steps through application APIs. Never owns business calculations or authoritative state.

### Power BI

Presentation layer. Consumes `analytics_sourcing` views through the `bopf_bi_reader` role (read-only, denied base tables and all writes). DAX measures aggregate imported view columns; no KPI formulas live in the model.

### AI Provider Gateway (future)

A controlled interface for LLM access — provider selection, structured output enforcement, timeouts, usage tracking, and execution metadata. One provider initially.

### ML Services (future)

Anomaly detection, introduced after a deterministic historical baseline is established and evaluated. Probabilistic signals inform human review; they do not make final business decisions.

### DVC / MLflow (future)

Introduced only when predictive modeling begins. DVC versions datasets, pipeline definitions, and model artifacts. MLflow tracks experiments and manages model lifecycle. Neither is a platform-wide dependency.

---

## 5. Data Flow

### Ingestion

```
External Source → Connector → Raw Capture → Schema Validation
    → [Invalid] Quarantine
    → [Valid] Normalization → Entity Resolution → Domain Persistence
    → Analytical Read Models → KPIs & Exceptions
```

The platform distinguishes: data as received · structurally valid · normalized · business-reconciled · available for authoritative calculations. An ambiguous entity match is never silently resolved.

### Asynchronous Job Execution

```
User/Integration → POST job → PostgreSQL (QUEUED) → Worker claims (SKIP LOCKED)
    → Handler executes → PostgreSQL (SUCCEEDED / FAILED / RETRY_SCHEDULED)
    → GET job/{id} → current status
```

### Report Generation

```
Authorized request → Job submitted → Worker: validate period → retrieve analytics
    → calculate KPIs → retrieve exceptions → snapshot cutoff
    → [optional] LLM narrative → validate narrative → persist metadata
    → DRAFT → VALIDATED (human) → PUBLISHED
```

### Power BI Refresh

```
Worker: sourcing.analytics_refresh → replace analytics_sourcing tables
    → stamp data_cutoff_at → bopf_bi_reader role reads v_* views
    → scheduled refresh (not per-event)
```

---

## 6. API & Integration Contracts

### Versioning

All externally consumed contracts are versioned:

- Platform API: `/api/v1/platform/...`
- Sourcing API: `/api/v1/sourcing/...`

Breaking changes require a new version. Internal refactoring within a stable contract does not.

### Endpoint Inventory

| Endpoint | Method | Purpose | Auth |
|---|---|---|---|
| `/health` | GET | Platform liveness | Public |
| `/api/v1/platform/health` | GET | Critical-dependency health | `platform.health.read` |
| `/api/v1/platform/readiness` | GET | Database and registry readiness | `platform.health.read` |
| `/api/v1/platform/modules` | GET | Registered module list | `platform.modules.read` |
| `/api/v1/platform/modules/{id}/health` | GET | Module health | `platform.modules.read` |
| `/api/v1/platform/jobs` | POST | Submit asynchronous job | `platform.jobs.submit` |
| `/api/v1/platform/jobs/{id}` | GET | Job status and result | `platform.jobs.read` |
| `/api/v1/sourcing/health` | GET | Sourcing liveness | `sourcing.read` |
| `/api/v1/sourcing/status` | GET | Sourcing operational status | `sourcing.read` |
| `/api/v1/sourcing/ingestions` | POST | Initiate data ingestion | `sourcing.ingest` |
| `/api/v1/sourcing/suppliers` | GET | Supplier retrieval | `sourcing.read` |
| `/api/v1/sourcing/requisitions` | GET | Requisition retrieval | `sourcing.read` |
| `/api/v1/sourcing/quotes` | GET | Quote retrieval | `sourcing.read` |
| `/api/v1/sourcing/purchase-orders` | GET | Purchase order retrieval | `sourcing.read` |
| `/api/v1/sourcing/deliveries` | GET | Delivery retrieval | `sourcing.read` |
| `/api/v1/sourcing/exceptions` | GET | Exception retrieval | `sourcing.read` |
| `/api/v1/sourcing/exceptions/{id}/decisions` | POST | Record exception decision | `sourcing.approve` |
| `/api/v1/sourcing/reports` | POST | Initiate report generation | `sourcing.manage` |
| `/api/v1/sourcing/reports/{id}` | GET | Report generation status | `sourcing.read` |

Long-running operations return `HTTP 201 Created` with a `job_id`. `GET /api/v1/platform/jobs/{id}` returns current status.

### Domain Event Envelope

```json
{
  "event_id": "uuid",
  "event_type": "sourcing.exception.created.v1",
  "event_version": 1,
  "occurred_at": "2026-11-05T12:00:00Z",
  "producer": "sourcing",
  "correlation_id": "uuid",
  "subject": "exception-id",
  "payload": {}
}
```

Events carry only the information the consumer needs. Sensitive content is not copied into events. Consumers must be idempotent; delivery is at-least-once. Breaking changes require a new version suffix.

### Integration Boundaries

n8n may: receive approved events, invoke application endpoints, trigger scheduled jobs, deliver notifications.

n8n must not: write to Sourcing or platform tables, reimplement KPI calculations, override authorization, treat email delivery as an approval, or execute unvalidated LLM instructions.

---

## 7. Deployment Architecture

### Local Development

Docker Compose: `api` + `worker` + `db` (PostgreSQL 16). n8n is added when workflow orchestration is implemented. Power BI Desktop is external.

```mermaid
flowchart LR
    API[FastAPI :8000] --> DB[(PostgreSQL 5432)]
    WORKER[Worker] --> DB
```

### Production — AWS Reference

| Component | Service |
|---|---|
| API & workers | ECS Fargate (independently scalable) |
| HTTP entry point | Application Load Balancer |
| Database | Amazon RDS for PostgreSQL |
| File/artifact storage | Amazon S3 |
| Container registry | Amazon ECR |
| Secrets | AWS Secrets Manager |
| Workload permissions | IAM |
| Logs & metrics | Amazon CloudWatch |
| CI/CD | GitHub Actions |

### Deployment Pipeline

```
Build image → Quality gates (Ruff · Mypy · Pytest) → Security scan
    → Database migration job (operator-controlled, Alembic)
    → Deploy application → Health verification → Release
```

Migrations are always a separate controlled step, never executed automatically at API startup. Use backward-compatible schema changes (expand → migrate → contract).

---

## 8. Security & Governance Requirements

| Area | Requirement |
|---|---|
| Authentication | OIDC/OAuth2; JWT for API requests; service-to-service auth for workers |
| Authorization | Module-aware RBAC; permissions enforced at every route; least-privilege |
| Secrets | Managed secret store in production; `.env` never committed |
| Database | Schema-scoped roles; `bopf_bi_reader` denied base tables and all writes |
| Encryption | TLS in transit; encryption at rest |
| LLM inputs | Supplier communications are untrusted; strict separation between data and instructions |
| Audit | Business actions, approval decisions, and AI executions recorded with identity, timestamp, and evidence |
| Dependencies | Pinned in `uv.lock`; vulnerability scanning in CI |

**AI governance.** An LLM must not: ignore its classification schema, reveal confidential data, approve its own commercial proposal, or produce output that becomes executable without passing deterministic validation. Human review is enforced by application policy, not by model confidence.

**Initial roles:**

| Role | Permissions |
|---|---|
| Platform Administrator | `platform.*` |
| Operations Analyst | `sourcing.read` |
| Operations Manager | `sourcing.read`, `sourcing.manage`, `sourcing.approve` |
| Executive Viewer | `sourcing.read` (reports only) |
| Integration Service | Authorized automated operations |

---

## 9. Observability, Reliability & Operational Targets

### Core Metrics

| Area | Key signals |
|---|---|
| API | Request volume · error rate · latency |
| Jobs | Queue depth · processing duration · retry rate · failure rate |
| Ingestion | Success rate · record counts · validation failures |
| Analytics | Refresh duration · data cutoff age |
| Reporting | Generation success · correction rate |
| LLM (future) | Latency · token usage · cost · failure rate |
| Data quality | Unlinked records · duplicates · quarantine volume |

A `correlation_id` connects every API request, job, worker execution, and event span. This is trace-only and never used for authorization.

### Reliability Requirements

| Scenario | Expected behavior |
|---|---|
| API process restarts | Durable jobs remain in PostgreSQL; no loss |
| Worker crashes mid-job | Lease expires; sweeper moves to `RETRY_SCHEDULED`; next attempt continues |
| Duplicate source record | Fingerprint/identity deduplication prevents duplicate business entity |
| n8n unavailable | Events remain in outbox for later delivery |
| LLM unavailable | No unvalidated result accepted; job fails with explicit error |
| Database unavailable | Readiness probe fails; new jobs not accepted |
| Power BI refresh fails | Platform reports stale data; alert emitted |
| Human approval pending | Business case explicitly unresolved; no silent progression |

Numerical SLOs are defined after baseline measurement, not before.

---

## 10. Testing & Engineering Quality

### Test Layers

| Layer | Purpose |
|---|---|
| Unit | Domain rules, KPI calculations, validation logic, decision policies |
| Integration | PostgreSQL repositories, API behavior, connector adapters |
| Contract | API schemas, module manifests, event envelope compatibility |
| Architecture | Forbidden dependencies and module boundary violations |
| Failure / resilience | Retries, idempotency, worker interruption, duplicate delivery |
| AI / ML evaluation | Classification quality, extraction accuracy, schema compliance |
| End-to-end | Complete business flows from ingestion to report |

### Mandatory Failure Scenarios

The following must become explicit regression tests:

1. Same source record imported twice — no duplicate entity created.
2. Supplier message references unknown purchase order — marked unresolved, not silently dropped.
3. Worker terminated after processing but before recording completion — retry completes without duplicate effect.
4. Report request submitted twice — idempotency key prevents duplicate generation.
5. LLM returns malformed structured output — rejected as validation failure.
6. Provider rate-limit response — bounded retry with backoff, not an endless loop.
7. Duplicate event delivered to n8n — idempotent processing, no duplicated business effect.
8. Database unavailable during processing — job fails; readiness probe reflects the outage.
9. Approval submitted by unauthorized user — rejected at the application boundary.

### Quality Gates

| Gate | Tooling |
|---|---|
| Lint & format | Ruff |
| Static type checking | Mypy (strict) |
| Automated tests | Pytest against PostgreSQL 16 service container |
| Payload validation | Pydantic; Pandera for tabular data |
| Dependency vulnerability | Scanning in CI |
| Container image scan | On production builds |
| Architecture boundaries | Import-boundary tests |

---

## 11. Blueprint Acceptance Criteria

This blueprint is ready to guide implementation when the following conditions are met.

**Platform architecture**
- BOPF and business-module responsibilities are clearly separated.
- Each module has explicit database schema ownership.
- The module registration contract and allowlist are defined.
- Bootstrap responsibilities are documented and reproducible.

**Integration architecture**
- API contracts and event envelopes are defined.
- n8n ownership and prohibited operations are documented.
- Background job execution is fully independent of API request execution.
- Retry and idempotency behavior is specified.

**Data and AI**
- Data quality and provenance boundaries are explicit.
- KPI ownership is unambiguous (Sourcing module, not Power BI).
- ML and LLM responsibilities are separated from deterministic rules.
- Human approval requirements for consequential AI outputs are defined.

**Operations**
- Local, staging, and production environments are specified.
- Database migration ownership and execution process are documented.
- Security requirements and audit obligations are defined.
- Testing layers and deployment gates are specified.

---

## 12. Architectural Review — Decisions to Preserve Before Implementation

Four choices require particular protection because they are easy to erode incrementally.

**The platform must stay smaller than the business modules.** It is tempting to build a sophisticated registry, generic event engine, and abstraction layer first. The platform should contain only capabilities the Sourcing module actually consumes. Over-engineering the foundation delays the first working module and rarely pays back.

**n8n must not become a second backend.** Its purpose is coordination. Python owns data processing, business rules, model inference, and application state. This boundary makes n8n replaceable without rewriting business logic.

**Extensibility must be tested, not only documented.** The architecture's central promise — that adding a second module does not require changing the first — should be verified. A minimal Finance module with its own schema, manifest, and permission, that registers and routes without touching Sourcing code, is the acceptance test for the platform boundary.

**DVC must stay an ML engineering tool.** It versions datasets, pipelines, and model artifacts for modules that require modeling. It is not a mechanism for versioning every incoming business file or database change, and it carries no production monitoring responsibility. Those belong to the Job Execution Service.

---

## 13. Future Enhancements

These are design targets, not current requirements. They are recorded so the existing architecture is not inadvertently closed off to them.

| Enhancement | Trigger condition |
|---|---|
| Additional business modules (Finance, Inventory, Logistics) | Approved business requirement |
| ML anomaly detection (Sourcing) | Sufficient historical data; deterministic baseline established |
| LLM classification and narrative generation | M5–M6 scope; evaluation dataset defined |
| n8n workflow automation and approvals | M7 scope |
| Transactional outbox delivery | First external consumer registered |
| Multi-provider LLM routing | Second provider requirement and cost/reliability evidence |
| Dedicated analytical warehouse | Data volume or query latency requires it |
| Redis / dedicated job queue | Measured contention or throughput constraint |
| Kubernetes | ECS Fargate no longer meets deployment requirements |
| Multi-tenancy | Concrete multi-customer requirement approved |
| Power BI Service scheduled refresh | Production deployment; licensing confirmed |
| Staging environment | Pre-production release process established |

Each enhancement requires an approved requirement and, where the change is architecturally significant, an ADR before implementation.

---

*Document status: Accepted pre-implementation baseline. Implementation status, realized structures, and ADR rationale are maintained in `reports/docs/architecture/system_design.md`.*
