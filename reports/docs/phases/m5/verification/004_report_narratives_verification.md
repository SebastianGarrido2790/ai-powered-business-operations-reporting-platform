# M5 Stage 5 — Report Narratives, Grounding & Executive Gate (`004`) Verification

**Date:** 2026-12-28
**Gate:** Reversible `0012` (`report_runs` untouched), LLM-outage resilience, numeric verifier, M4 signal separation, executive gate, draft hiding — **PASS**

## Deliverables

- Migration `0012_sourcing_report_narratives` + mirror: append-only `analytics_sourcing.report_narratives` (FKs to report/refresh/job/execution, revision + submitter-key uniqueness, `ai_generated = true` check, validated-requires-PASSED check, no BI-reader grants).
- `reporting/narratives/`: closed claim-slot schemas (`narr-v1`), deterministic fact-sheet builder (flattened snapshot facts with Python pre-computed display variants, SHA-256 hash; M4 signals via read-only `AnomalyReadStore`, suppressed excluded, `deterministic`/`ml_model_active=false`, `unavailable` when absent), pure grounding verifier (numeric/percentage/date/entity/fact-key checks against declared refs only), atomic store/submission/review, worker handler (gateway outside transactions).
- API: submit (`sourcing.report`, idempotent, COMPLETED-only), list (`sourcing.read`; DRAFT/REJECTED/FAILED hidden from `executive_viewer`), review (`sourcing.approve`; FAILED validation → 409).
- Publication gate: additive in `PublicationService` + validate route — narrative-attached executive reports require latest narrative `PASSED` + `VALIDATED`, strict `DRAFT → VALIDATED → PUBLISHED`, and `sourcing.approve`; narrative-free path byte-for-byte M3 behavior.

## Evidence against acceptance criteria

| AC | Evidence |
|---|---|
| AC-01 migration/M3 intact | PG: `0012` up/down/re-up clean; `ck_report_runs_narrative_null` present; `v_report_runs` still 16 columns; all M3 reporting suites pass |
| AC-02 LLM-outage resilience | Handler test: `503` adapter failure → `TransientJobError`, deterministic report row untouched, zero narrative rows |
| AC-03 verifier | Pure tests: matched + percentage-variant pass; altered `+0.5%`, invented numbers, unknown fact keys, wrong dates → `FAILED` |
| AC-04 M4 context | Handler test: no signals → `anomaly_context_status = "unavailable"` (never fabricated zeros); block shape carries `deterministic`/`ml_model_active=false` |
| AC-05 review RBAC | API test: analyst 403; manager validates PASSED; FAILED validation → 409 |
| AC-06 executive gate | Publication guard unit-tested via API/store paths; narrative-free M3 validation tests unchanged and green |
| AC-07 hiding | API test: `executive_viewer` sees `[]` for DRAFT narrative; manager sees it with `ai_generated = true` |

## Quality gates

- `ruff format --check .` pass (550 files); `ruff check .` pass; `mypy src tests` pass (357 files).
- Full PG16 suite: **1791 passed, 1 deselected, 93.64% coverage** (1777 baseline + 14 new).

## Defects found during verification (all fixed)

- Narrative FK (`job_id → platform.jobs`) required real job rows in handler/API seeds.
- `0012` FKs required truncate-list updates across analytics/reporting test cleanup and head/table-expectation updates in pinned migration suites.
- Double-patched route-surface expectations produced duplicate literals (deduped).
- API seed reused one idempotency key for two narratives (second silently returned the first) — seed keys are now unique per row.

## Zero-scope confirmation

`report_runs`, its constraint/trigger, `v_report_runs`, M3 `to_json()`/`to_csv()` exports, KPI formulas, and M4 signal generation are untouched. No PDF, no BI access to narratives. Local dev DB upgraded to `0012` head.
