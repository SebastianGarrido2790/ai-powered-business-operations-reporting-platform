# 004 — Tasks

**Parent spec:** [`spec.md`](spec.md) · **Plan:** [`plan.md`](plan.md)  
**Status:** **Approved** 2026-12-20

- [ ] **1.1** Create migration `0012_sourcing_report_narratives.py` and `narratives/tables.py`; verify upgrade/downgrade and zero change to `report_runs` or `v_report_runs`.
- [ ] **1.2** Implement `narratives/fact_sheet.py` (immutable `report_runs` + optional read-only `AnomalyReadStore`, `deterministic` / `ml_model_active = false`, `unavailable` state, SHA-256 hash) and `schemas.py` (`extra="forbid"`).
- [ ] **1.3** Implement `narratives/prompts.py` (`narr-v1`) and pure `narratives/verifier.py` (numeric, percentage, currency, date, entity/KPI token checks + explicit rounding rules).
- [ ] **1.4** Implement `narratives/store.py` and `handler.py`; register `sourcing.report_narrative_generation` in `module.py`.
- [ ] **1.5** Implement `api/narrative_routes.py` (`POST /reports/{id}/narratives`, `GET /reports/{id}/narratives` with draft hiding, `POST /reports/{id}/narratives/{narrative_id}/review` with `sourcing.approve`) and mount in `router.py`.
- [ ] **1.6** Add narrative-aware gate to `PublicationService.validate_executive_report()` (blocking `DRAFT`/`REJECTED`/`FAILED`; strict `DRAFT → VALIDATED → PUBLISHED` + `sourcing.approve` when narrative attached; narrative-free path unchanged).
- [ ] **1.7** Add focused tests (migration, verifier edge cases, M4 `unavailable`, LLM-outage resilience, idempotency, review RBAC, executive gate, `executive_viewer` hiding) and confirm all M3 reporting tests pass unchanged.
- [ ] **1.8** Run `ruff format --check`, `ruff check`, `mypy src tests`, `pytest`; file `verification/004_report_narratives_verification.md`.
