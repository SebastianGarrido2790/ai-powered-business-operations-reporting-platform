# 003 — Implementation Plan

**Parent spec:** [`spec.md`](spec.md) · **Execution stage:** 4  
**Status:** **Approved** 2026-12-20

## 1. Proposed File Layout

- `database/migrations/versions/0011_sourcing_communications.py`
- `config/sourcing/ai_routing.yaml` — consequential intents, PO-requiring intents, advisory confidence threshold (`0.80`), YAML version
- `src/app/core/security/permissions.py` — add `SourcingPermission.APPROVE = "sourcing.approve"` to `operations_manager` only
- `src/app/modules/sourcing/manifest.yaml` & `module.py` — bump `0.4.0 → 0.5.0`, add `ai_intelligence` capability and `sourcing.approve` permission, register `sourcing.message_processing`
- `src/app/modules/sourcing/communications/`
  - `tables.py` — SQLAlchemy Core mirrors for `supplier_messages` & `message_ai_assessments`
  - `schemas.py` — closed Pydantic extraction & API request/response models (`extra="forbid"`)
  - `routing.py` — atomic `ai_routing.yaml` loader + config hash + pure composite routing rule
  - `prompts.py` — immutable versioned prompt template (`comm-v1`) with strict instruction/data delimiter
  - `resolution.py` — pure exact deterministic lookup reusing Sourcing identifier conventions + verbatim evidence-span check
  - `store.py` — message/assessment persistence & idempotent review transition (no curated ERP writes)
  - `handler.py` — `MessageProcessingHandler` (`sourcing.message_processing`)
- `src/app/modules/sourcing/api/communication_routes.py` — wired in `router.py`
- Tests: `tests/test_sourcing_communications_migration.py`, `test_sourcing_communications_resolution.py`, `test_sourcing_communications_handler.py`, `test_sourcing_communications_api.py`, update `test_sourcing_permissions.py` / `test_sourcing_api_permissions.py`

## 2. Key Design Choices

- **No cross-schema FK requirement:** `llm_execution_id` references `platform.llm_executions.execution_id` logically (or FK without cascade) — match existing `report_runs.job_id` convention in `sourcing`/`analytics_sourcing` (UUID referencing `platform.jobs.id`).
- **Transaction discipline:** Insert raw message + `platform.jobs` row in one atomic submission transaction. Worker executes `LlmGateway` **outside** any DB transaction, then opens a short transaction to insert the assessment row.
- **Review immutability:** AI columns are never overwritten during human review; `CORRECTED` writes `corrected_payload` separately. Allow review only from `PENDING_REVIEW` (or explicitly documented single transition from `NOT_REQUIRED` if manager flags an issue — keep minimal: `PENDING_REVIEW → APPROVED | REJECTED | CORRECTED`).

## 3. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| `manifest.yaml` version bump breaks existing manifest tests | Search and update version assertions cleanly; verify backward compat with existing platform version checks |
| Raw body accidentally logged on handler error | Catch exceptions and emit `message_id`, `job_id`, `error_code` only; rely on `filters.py` as defense in depth |
| `sourcing.read` leaks raw comms to `executive_viewer` | Guard message list/detail routes with explicit permission excluding `executive_viewer` (`sourcing.report`) |
