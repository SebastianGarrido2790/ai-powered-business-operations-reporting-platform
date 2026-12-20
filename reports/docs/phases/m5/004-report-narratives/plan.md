# 004 — Implementation Plan

**Parent spec:** [`spec.md`](spec.md) · **Execution stage:** 5  
**Status:** **Approved** 2026-12-20

## 1. Proposed File Layout

- `database/migrations/versions/0012_sourcing_report_narratives.py`
- `src/app/modules/sourcing/reporting/narratives/`
  - `tables.py` — SQLAlchemy Core mirror for `analytics_sourcing.report_narratives`
  - `schemas.py` — closed Pydantic claim-slot output & API request/response models (`extra="forbid"`)
  - `fact_sheet.py` — deterministic `fact_sheet` builder (immutable `report_runs` + optional read-only `AnomalyReadStore`) + SHA-256 hash
  - `verifier.py` — pure deterministic numeric/percentage/currency/date/entity/fact-key verifier
  - `prompts.py` — immutable versioned prompt template (`narr-v1`)
  - `store.py` — atomic submission/revision store, completion write, and review transition
  - `handler.py` — `ReportNarrativeHandler` (`sourcing.report_narrative_generation`)
- `src/app/modules/sourcing/reporting/publication.py` — minimal additive guard when a narrative exists for an executive report
- `src/app/modules/sourcing/api/narrative_routes.py` — mounted in `router.py`
- `src/app/modules/sourcing/module.py` — register `sourcing.report_narrative_generation`
- Tests: `tests/test_sourcing_narratives_migration.py`, `tests/test_sourcing_narratives_verifier.py`, `tests/test_sourcing_narratives_handler.py`, `tests/test_sourcing_narratives_api.py` (keep all existing `test_sourcing_reporting_*.py` green unchanged!)

## 2. Grounding Verifier Rules (Minimal, Deterministic)

- Extract numeric tokens with regex handling thousands separators, decimals, `%`, and ISO/symbol currency markers, plus `SYN-*` / KPI-code identifiers.
- For each claim, build the allowed token set strictly from the values (and pre-computed display variants, e.g., `0.9234` → `92.3%` / `92.34%`) of the claim's declared `fact_refs` entries.
- Reject any unmatched number, mismatched percentage/currency, or unknown `fact_key` — never guess or auto-correct prose.
- Non-numeric prose still receives human review (`DRAFT → VALIDATED`).

## 3. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| False positives from benign prose counts (e.g., "top 3") | Document allowed non-metric phrasing or instruct template to cite `fact_key` counts; prefer conservative rejection over silent bypass |
| `PublicationService` breaks M3 tests | Gate applies strictly when `report_narratives` has rows for that `report_run_id`; narrative-free path unchanged |
| M4 signal period spans multi-month `on_demand` | Filter `detection_period` across every month overlapping `[period_start, period_end]` |
