# M5 Stage 4 — Communication Intelligence & `sourcing.approve` (`003`) Verification

**Date:** 2026-12-26
**Gate:** Reversible `0011`, idempotent ingestion, worker execution, exact resolution, composite routing, `sourcing.approve` RBAC, zero ERP mutation — **PASS**

## Deliverables

- Migration `0011_sourcing_communications` + `communications/tables.py` mirrors: immutable `supplier_messages` (unique `(source_id, external_message_id)`, SHA-256 format check), append-only `message_ai_assessments` (unique `(message_id, job_id)`, closed intent/urgency/review-status checks, confidence range, FKs to message/job/`llm_executions`, zero M6 columns).
- `sourcing.approve` (`SourcingPermission.APPROVE`) granted exclusively to `operations_manager`; manifest `0.5.0` + `ai_intelligence` capability; `MODULE_VERSION` synced.
- `config/sourcing/ai_routing.yaml` + atomic loader with content hash; pure composite routing (other_unknown / consequential / non-MATCHED resolution / failed deterministic check / advisory confidence < 0.80).
- Closed extraction schema (`extra="forbid"`, nullable fields), prompt `comm-v1` (static instructions, delimited untrusted block, zero tools), exact deterministic resolution (upper-case identifier normalization, `normalize_supplier_key`, dual-PO `AMBIGUOUS`, `SUPPLIER_MISMATCH`, `MISSING_REFERENCE`) + verbatim evidence-span verification.
- Worker `sourcing.message_processing`: gateway call outside DB transactions (store used only for reads/writes around it), assessment persisted idempotently, job completes via normal `SUCCEEDED` path (never `NEEDS_REVIEW`), transient/permanent LLM errors mapped to `TransientJobError`/`PermanentJobError`.
- API: `POST /messages` (`sourcing.ingest`; 201 created / 200 duplicate / 409 conflict, atomic message+job), `GET /messages[/{id}]` (`sourcing.report` — `executive_viewer` denied 403), review endpoint (`sourcing.approve`; `reviewed_by` from identity only; `PENDING_REVIEW → APPROVED|REJECTED|CORRECTED`; AI columns never overwritten, `corrected_payload` separate).
- Handler registered in `register_job_handlers()` with Gemini adapter + execution store + routing policy loaded from repo-root config.

## Evidence against acceptance criteria

| AC | Evidence |
|---|---|
| AC-01 migration | PG: `0011` up from `0010`, downgrade drops only the two tables (M2 tables intact), re-upgrade clean; exact column sets, zero M6 columns |
| AC-02 idempotency | API test: 201 → duplicate 200 (same message) → conflicting body 409; handler replay returns same assessment, exactly 1 row |
| AC-03 resolution states | Pure tests: MATCHED / UNRESOLVED / MISSING_REFERENCE / AMBIGUOUS (dual PO) / SUPPLIER_MISMATCH + verbatim span checks (whitespace-only normalization) |
| AC-04 routing | Pure tests for all five triggers → `PENDING_REVIEW`; handler test: consequential intent → `PENDING_REVIEW` with job completion via normal path |
| AC-05 RBAC | Permission unit test (only manager holds `sourcing.approve`); API test: analyst/executive/platform_admin/integration_service → 403 on review; executive_viewer → 403 on message reads; manager succeeds |
| AC-06 injection safety | Prompt frames data as untrusted with zero authority; gateway strict-schema validation + deterministic checks cannot be suppressed by message text (fake-adapter handler tests: permanent malformed output rejected, transient mapped); zero curated writes by construction (store touches only message/assessment/job tables) |
| AC-07 review preservation | API test: `CORRECTED` keeps original `intent`, stores `corrected_payload`, `reviewed_by` = caller subject, server timestamp/correlation recorded |

## Quality gates

- `ruff format --check .` pass (535 files); `ruff check .` pass; `mypy src tests` pass (344 files).
- Full PG16 suite: **1777 passed, 1 deselected, 93.88% coverage**.

## Defects found during verification (all fixed)

- `@router` handlers missing `Annotated[..., Depends(...)]` fell back to runtime annotation resolution → query-param 422s; plus `from __future__ import annotations` broke FastAPI/Pydantic resolution under the newer FastAPI — removed the future import in the routes module (matching sibling modules).
- `0011` FKs required truncate-list updates across test cleanup (`conftest`, persistence, M3 acceptance) and head/table/FK expectation updates in pinned migration suites.
- Handler test seeding needed full curated provenance rows (ingestion run + source record with JSON provenance).
- Routing-config path in worker registration off by one parent (`parents[4]`).

## Zero-scope confirmation

No changes to M2 ingestion/`sources.yaml`, M3 reporting/`report_runs`, M4 anomaly code/tables, or curated ERP schemas; no exception-workflow tables, fuzzy matching, BI views, or outbound calls. Local dev DB upgraded to `0011` head.
