# 003 — Tasks

**Parent spec:** [`spec.md`](spec.md) · **Plan:** [`plan.md`](plan.md)  
**Status:** **Approved** 2026-12-20

- [ ] **1.1** Create migration `0011_sourcing_communications.py` and `communications/tables.py`; test upgrade/downgrade and confirm zero changes to M2/M3/M4 tables.
- [ ] **1.2** Add `sourcing.approve` (`operations_manager` only) to `permissions.py`; update `manifest.yaml`/`module.py` (`0.5.0`, `ai_intelligence`); update permission tests.
- [ ] **1.3** Add `config/sourcing/ai_routing.yaml`, `communications/schemas.py` (closed taxonomy/extraction models), `routing.py` (loader + composite rule), and `prompts.py` (`comm-v1`).
- [ ] **1.4** Implement `communications/resolution.py` (exact deterministic identifier + `normalized_name_key` lookup, `SUPPLIER_MISMATCH`, `MISSING_REFERENCE`, verbatim evidence-span verifier).
- [ ] **1.5** Implement `communications/store.py` and `handler.py`; register `sourcing.message_processing` in `SourcingModuleContract.register_job_handlers()`.
- [ ] **1.6** Implement `api/communication_routes.py` (`POST /messages`, `GET /messages`, `GET /messages/{id}`, `POST /messages/{id}/assessments/{assessment_id}/review`) and mount in `router.py`.
- [ ] **1.7** Add full tests (migration, resolution states, composite routing, idempotent replay, worker retry/permanent failure, prompt-injection fixtures, RBAC all 5 roles, `executive_viewer` denial, zero ERP mutations).
- [ ] **1.8** Run `ruff format --check`, `ruff check`, `mypy src tests`, `pytest`; file `verification/003_communication_intelligence_verification.md`.
