# 004 — Report Narratives, Grounding Verifier & Executive Publication Gate

**Phase:** M5 — AI Intelligence  
**Status:** **Approved** 2026-12-20 (decisions `D-03`, `D-07`, `D-07.1`, `D-07.2`, `D-08`, `D-09` approved 2026-12-18)  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Execution stage:** Stage 5  
**Governing requirements:** PRD MVP-11, FR-REP-06–08, FR-HUM-01/03/04/07 · M4→M5 signal contract (`m4/verification/stage_7_verification.md` §4) · ADR-003, ADR-005, ADR-009, ADR-010, ADR-013 · INV-006, INV-008–012, INV-014–016

---

## 1. Purpose & Scope

Generate grounded, versioned narrative explanations over immutable M3 `report_runs` snapshots (plus optional read-only M4 `sourcing.anomaly_signals`) in a **separate** table (`analytics_sourcing.report_narratives`), verified deterministically for numeric/entity consistency and gated by `sourcing.approve` before executive publication — leaving `report_runs`, its immutability trigger/constraint, and M3 exports untouched.

**Included:** Migration `0012_sourcing_report_narratives`, deterministic `fact_sheet` builder (+ optional M4 signal block), prompt template (`narr-v1`), structured claim-slot output + deterministic numeric/entity grounding verifier, worker handler `sourcing.report_narrative_generation`, narrative submit/read/review endpoints, `PublicationService` executive gate when a narrative is attached.

**Excluded:** Altering `report_runs` columns/`ck_report_runs_narrative_null`/`trg_report_runs_snapshot_immutable`, changing `v_report_runs` (16 columns), modifying M3 default `to_json()`/`to_csv()` exports, PDF rendering, modifying M3 KPI formulas or M4 signal generation.

## 2. Functional Requirements (EARS)

- **FR-RN-01** — `analytics_sourcing.report_narratives` (`0012`) shall store append-only versioned narratives linked to `report_runs(id)` and `refresh_runs(refresh_run_id)` without altering `report_runs`, its constraint/trigger, or `v_report_runs`.
- **FR-RN-02** — The deterministic `fact_sheet` builder shall assemble allowed facts exclusively from the immutable `report_runs` snapshot (`kpi_snapshot`, `risk_summary`, `evidence_refs`, period, cutoff, catalog versions), pre-computing display variants (e.g., ratio and percentage) in Python, and compute SHA-256 `fact_sheet_hash`.
- **FR-RN-03** — When M4 signals exist for the covered month(s), `fact_sheet` shall include non-suppressed `sourcing.anomaly_signals` (filtered by `supplier_id` for `on_demand`) in a separate `anomaly_context` block labeled `detection_method = "deterministic"` and `ml_model_active = false`. When absent, it shall set `anomaly_context_status = "unavailable"` (never "0 anomalies").
- **FR-RN-04** — Prompt template (`narr-v1`) shall supply only the closed `fact_sheet`, instruct zero arithmetic/extrapolation, and require structured JSON output with `sections` (`summary`, `kpi_highlights`, `risk_and_anomalies`, `limitations`), each claim carrying `text` and `fact_refs` (`list[str]`).
- **FR-RN-05** — The deterministic grounding verifier shall parse numeric tokens (integers, decimals, percentages, currency amounts, counts, dates) and KPI/entity references in every claim `text` and confirm every token matches a value bound to that claim's declared `fact_refs` (exact match or explicit rounding rule) and every `fact_key` exists. Any mismatch marks `grounding_status = FAILED` and records structured `grounding_errors` — **never** eligible for `VALIDATED`.
- **FR-RN-06** — `POST /api/v1/sourcing/reports/{id}/narratives` (`sourcing.report`) shall enqueue `sourcing.report_narrative_generation` idempotently (only for `COMPLETED` reports). Deterministic report completion shall remain unaffected when the LLM provider is down or returns errors.
- **FR-RN-07** — Every narrative shall carry `ai_generated = true`, `model_id`, `prompt_version`, `schema_version`, `llm_execution_id`, `grounding_status`, and `review_status` (`DRAFT` | `VALIDATED` | `REJECTED`).
- **FR-RN-08** — `GET /api/v1/sourcing/reports/{id}/narratives` (`sourcing.read`) shall hide `DRAFT`, `REJECTED`, and `grounding_status = FAILED` narratives from callers lacking `sourcing.report`, `sourcing.manage`, or `sourcing.approve` (matching `_hidden_draft()`).
- **FR-RN-09** — `POST /api/v1/sourcing/reports/{id}/narratives/{narrative_id}/review` shall require `sourcing.approve`, derive `reviewed_by` strictly from `identity.subject`, forbid validating a `FAILED` grounding narrative (`409`), and transition `DRAFT → VALIDATED | REJECTED`.
- **FR-RN-10** — `PublicationService.validate_executive_report()` shall block validating/publishing a `monthly_executive_summary` if **any** narrative exists for it and the selected/latest narrative is not both `grounding_status = PASSED` and `review_status = VALIDATED` (and enforce strict `DRAFT → VALIDATED → PUBLISHED` plus `sourcing.approve` when a narrative is attached). Narrative-free reports preserve existing M3 behavior.

## 3. Data Contract (`0012_sourcing_report_narratives`)

Revises `0011_sourcing_communications`:

- `analytics_sourcing.report_narratives`: `narrative_id` PK UUID, `report_run_id` FK → `analytics_sourcing.report_runs(id)` (`ON DELETE RESTRICT`), `analytics_refresh_run_id` FK → `refresh_runs(refresh_run_id)` (`ON DELETE RESTRICT`), `data_cutoff_at`, `job_id`, `llm_execution_id` nullable, `correlation_id`, `revision_number` (`>= 1`), `idempotency_key`, `submitted_by`, `prompt_version`, `schema_version`, `model_id`, `fact_sheet_hash`, `anomaly_context_status` (`CHECK IN ('included','unavailable')`), `sections` JSONB, `cited_facts` JSONB, `grounding_status` (`CHECK IN ('PASSED','FAILED')`), `grounding_errors` JSONB, `ai_generated` bool (`CHECK (ai_generated = true)` / default `true`), `review_status` (`CHECK IN ('DRAFT','VALIDATED','REJECTED')`), `reviewed_by`, `reviewed_at`, `review_correlation_id`, `review_notes`, `created_at`.
- Unique `(report_run_id, revision_number)` and `(submitted_by, idempotency_key)`.
- Check blocking `review_status = 'VALIDATED'` when `grounding_status <> 'PASSED'`.
- Leave `bopf_bi_reader` without access to `report_narratives` unless explicitly approved in a later phase.

## 4. Acceptance Criteria

- **AC-01** — `0012` upgrades from `0011` and downgrades cleanly; `report_runs`, `ck_report_runs_narrative_null`, `trg_report_runs_snapshot_immutable`, and 16-column `v_report_runs` remain unchanged; all M3 reporting tests pass untouched.
- **AC-02** — Deterministic report generation succeeds while the LLM adapter fails (`503`/timeout).
- **AC-03** — Grounding verifier accepts matched claims and flags invented numbers, altered percentages (`+0.5%`), unknown `fact_key`, and currency mismatches as `FAILED`.
- **AC-04** — M4 `anomaly_context` carries `deterministic` / `ml_model_active = false`; absent signals produce `unavailable` (never fabricated zeros).
- **AC-05** — Review endpoint requires `sourcing.approve` and rejects validating `grounding_status = FAILED` (`409`).
- **AC-06** — Executive report validation blocks `DRAFT`/`REJECTED`/`FAILED` narratives, enforces `DRAFT → VALIDATED → PUBLISHED` with an attached narrative, and still allows narrative-free deterministic validation.
- **AC-07** — `executive_viewer` sees only `VALIDATED` narratives (`ai_generated = true`) and never `DRAFT`/`REJECTED`/`FAILED`.
