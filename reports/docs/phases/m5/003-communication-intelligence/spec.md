# 003 — Supplier Communication Intelligence & `sourcing.approve`

**Phase:** M5 — AI Intelligence  
**Status:** **Approved** 2026-12-20 (decisions `D-03`, `D-05`, `D-05.1`, `D-06`, `D-06.1`, `D-08`, `D-09` approved 2026-12-18)  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Execution stage:** Stage 4  
**Governing requirements:** PRD MVP-08/10, §4.3, §6.4 #6, FR-AI-01–08, FR-DAT-08, FR-HUM-01/03–07, NFR-DAT-03/05 · ADR-002, ADR-003, ADR-005, ADR-009, ADR-013 · INV-003, INV-006, INV-008–014, INV-016

---

## 1. Purpose & Scope

Ingest untrusted supplier communications into an immutable Sourcing store, classify and extract structured attributes asynchronously through `LlmGateway`, validate and resolve references deterministically against curated Sourcing entities, route uncertain or consequential cases to human review via composite rules, and enforce `sourcing.approve` RBAC on human review decisions — without mutating curated ERP records or creating M6 exception workflows.

**Included:** Migration `0011_sourcing_communications`, `config/sourcing/ai_routing.yaml`, closed versioned taxonomy & extraction schema, prompt template (`comm-v1`), exact deterministic entity resolution, composite review router, worker handler `sourcing.message_processing`, `sourcing.approve` permission + `manifest.yaml` `0.5.0`, message submission/read/review endpoints.

**Excluded:** Changes to M2 5-entity ingestion/`sources.yaml`, fuzzy or embedding matching, curated ERP writes (`suppliers`, `requisitions`, `quotes`, `purchase_orders`, `deliveries`), M6 exception-workflow tables/escalation, outbound emails, real mailbox polling, BI views for raw messages.

## 2. Functional Requirements (EARS)

- **FR-CI-01** — `POST /api/v1/sourcing/messages` (`sourcing.ingest`) shall persist an immutable raw record in `sourcing.supplier_messages` and atomically enqueue `sourcing.message_processing`, returning `201` (`message_id`, `job_id`). Same `(source_id, external_message_id)` with identical `content_sha256` returns `200` with the existing record; conflicting hash returns `409`.
- **FR-CI-02** — The prompt template (`comm-v1`) shall separate static system instructions from delimited untrusted `subject`/`body`, grant zero tool/action authority, and request strictly typed JSON matching `CommunicationExtractionOutput` (`extra="forbid"`, closed enums, nullable fields, verbatim `evidence_spans`).
- **FR-CI-03** — The closed intent enum shall be: `delivery_delay`, `delivery_confirmation`, `shipment_update`, `price_change_or_quotation`, `quantity_discrepancy`, `po_clarification_request`, `general_inquiry`, `other_unknown`. Urgency (`low`, `medium`, `high`, `critical`, `unknown`) is explicitly advisory and never sets authoritative exception severity.
- **FR-CI-04** — Deterministic post-processing shall verify every `evidence_span` exists verbatim (after whitespace normalization) inside `supplier_messages.body`; unverified spans fail validation check and trigger review.
- **FR-CI-05** — Entity resolution shall perform **exact deterministic lookup only** against `purchase_orders.purchase_order_number`, `quotes.quote_number`, `requisitions.requisition_number`, `deliveries.delivery_number`, and `suppliers.normalized_name_key`, recording `MATCHED` (1 hit), `UNRESOLVED` (0 hits), `AMBIGUOUS` (>1 hits), `MISSING_REFERENCE` (PO-requiring intent without PO ref), or `SUPPLIER_MISMATCH` (resolved PO supplier ≠ resolved supplier).
- **FR-CI-06** — Composite review routing (`config/sourcing/ai_routing.yaml`) shall set `requires_review = true` and `review_status = PENDING_REVIEW` (with explicit `review_reasons`) if **any** of: (a) intent is `other_unknown`, (b) intent is consequential (`price_change_or_quotation`, `delivery_delay`, `quantity_discrepancy`), (c) resolution is not `MATCHED`, (d) deterministic check fails (evidence span, invalid currency/unit, conflicting extracted values), or (e) optional advisory model confidence `< threshold` (default `0.80`). Otherwise `review_status = NOT_REQUIRED`.
- **FR-CI-07** — Worker handler `sourcing.message_processing` shall persist an append-only row in `sourcing.message_ai_assessments` linked to `platform.llm_executions.execution_id`, preserve `correlation_id`, be idempotent per `(message_id, job_id)`, and complete the job as `JobStatus.SUCCEEDED` — **never** `JobStatus.NEEDS_REVIEW`.
- **FR-CI-08** — `sourcing.approve` shall be added to `SourcingPermission` and `manifest.yaml` (`0.5.0`, capability `ai_intelligence`), granted **exclusively** to `operations_manager`. `POST /api/v1/sourcing/messages/{message_id}/assessments/{assessment_id}/review` shall require `sourcing.approve`, derive `reviewed_by` strictly from `identity.subject`, allow `APPROVED | REJECTED | CORRECTED` (storing `corrected_payload` separately without overwriting AI output), record server timestamp/correlation/notes, and never mutate curated ERP tables.
- **FR-CI-09** — `GET /api/v1/sourcing/messages` and `GET /api/v1/sourcing/messages/{id}` shall deny `executive_viewer` (require `sourcing.report` or `sourcing.manage` or `sourcing.approve` — raw supplier communications and unreviewed assessments are restricted per NFR-DAT-03).

## 3. Data Contract (`0011_sourcing_communications`)

Revises `0010_platform_llm_executions`:

- `sourcing.supplier_messages`: `message_id` PK UUID, `source_id`, `external_message_id`, `content_sha256`, `received_at`, `sender_identifier`, `subject`, `body`, `data_origin`, `submitted_by`, `correlation_id`, `created_at`. Unique `(source_id, external_message_id)`. No update of body allowed by application contract.
- `sourcing.message_ai_assessments`: `assessment_id` PK UUID, `message_id` FK (`ON DELETE RESTRICT`), `job_id` UUID, `llm_execution_id` UUID nullable (FK-neutral or FK to `platform.llm_executions`), `correlation_id`, `prompt_version`, `schema_version`, `model_id`, `intent`, `suggested_urgency`, `advisory_confidence` (`Numeric(4,3)` nullable), `extracted_fields` JSONB, `evidence_spans` JSONB, `entity_resolution` JSONB, `validation_checks` JSONB, `requires_review` bool, `review_reasons` JSONB, `review_status` (`CHECK IN ('NOT_REQUIRED','PENDING_REVIEW','APPROVED','REJECTED','CORRECTED')`), `reviewed_by`, `reviewed_at`, `review_correlation_id`, `review_notes`, `corrected_payload` JSONB nullable, `created_at`. Unique `(message_id, job_id)`.
- Zero exception-workflow columns (`assignee`, `escalation`, `exception_severity`, `resolved_at`).

## 4. Acceptance Criteria

- **AC-01** — `0011` upgrades from `0010` and downgrades cleanly; zero changes to M2/M3/M4 tables.
- **AC-02** — Duplicate submission returns `200` (single job); conflicting body returns `409`; job replay writes no duplicate assessment.
- **AC-03** — All 5 entity-resolution states (`MATCHED`, `UNRESOLVED`, `AMBIGUOUS`, `MISSING_REFERENCE`, `SUPPLIER_MISMATCH`) and verbatim evidence-span verification pass deterministic tests.
- **AC-04** — Composite routing sends consequential, unknown, unresolved, failed-check, and low-confidence cases to `PENDING_REVIEW`; job status is `SUCCEEDED`.
- **AC-05** — `sourcing.approve` allows only `operations_manager`; `operations_analyst`, `executive_viewer`, `platform_admin`, and `integration_service` receive `403`. `executive_viewer` receives `403` on message reads.
- **AC-06** — Prompt-injection fixtures from `002` never suppress `PENDING_REVIEW`, force `APPROVED`, bypass schema validation, or mutate any curated ERP row.
- **AC-07** — Review preserves original AI output unchanged alongside `corrected_payload`, `reviewed_by`, `reviewed_at`, and `review_correlation_id`.
