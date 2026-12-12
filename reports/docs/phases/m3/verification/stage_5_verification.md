# M3 Stage 5 Verification: BI & Reporting API with RBAC

**SDD:** `005-bi-and-reporting-api`  
**Date:** 2026-12-03  
**Status:** Passed 2026-12-03; implementation and PostgreSQL verification passed; independent review passed with limitations; committed (`4a80ddb`–`3e3ca33`).  
**Database:** PostgreSQL 16.15, local `bopf_test` on `127.0.0.1:5433`; Alembic head `0008_report_validation_correlation`.

## Delivered

- Nine API operations under `/api/v1/sourcing/` for KPI reads, supplier scorecards, freshness, asynchronous refresh/report submission, report list/detail/export, and executive validation.
- Manifest `0.4.0` with `analytics` and `reporting` capabilities and `sourcing.report`/`sourcing.manage` declarations.
- Role permissions for platform admin, operations analyst, operations manager, integration service, and executive viewer, enforced by the existing `require_permission` boundary.
- Executive draft list filtering and 404 masking on detail/export for callers lacking report/manage permission.
- Optional `supplier_id` on on-demand report submission only, returned in report metadata.
- Bounded pagination on every list route, including `/kpis` (`limit=50` default, maximum 100).
- Migration `0008_report_validation_correlation`, storing validation-request correlation separately from report-submission correlation and protecting the validation audit fields.
- Request validation diagnostics omit rejected input and exception context, while preserving the shared platform error envelope with top-level correlation ID.

No route accepts a client-supplied actor. Submission and validation actors come from the authenticated identity.

## Approved Amendments

On 2026-12-03 the project owner approved:

1. Optional supplier scope in `POST /reports` for on-demand reports only.
2. Bounded pagination on `GET /kpis`, default 50 and maximum 100.
3. Migration `0008_report_validation_correlation` and separate durable correlation for validation actions.
4. Aligning the SDD error example with the existing shared platform envelope.

The amendments are recorded in SDD 005 spec, plan, and tasks.

## Verification Evidence

| Check | Result |
|---|---|
| `uv run ruff format --check .` | **391 files already formatted** |
| `uv run ruff check .` | **All checks passed** |
| `uv run mypy src tests` | **Success, no issues in 264 source files** |
| Stage 5 targeted API tests with PostgreSQL | **21 passed**, covering routes, caller idempotency, supplier scope, permission behavior, draft masking, validation correlation, and byte-for-byte JSON/CSV parity |
| Full `uv run pytest -q` with `BOPF_TEST_DATABASE_URL` | **1099 passed, 1 deselected**, 51 warnings; coverage **93.29%** (165.67 s) |
| Migration round-trip | `0008` downgraded to `0007` and upgraded; report validation correlation column and trigger verified by tests |
| Current Alembic head | `0008_report_validation_correlation` |

## Review

Independent fresh-context review returned **PASS WITH LIMITATIONS**. It verified route permissions, server-derived actors, draft masking, idempotency boundaries, and bounded pagination by source inspection. Its follow-up confirmed that validation correlation is stored separately and that the error example matches the shared platform envelope. The reviewer did not run tests; local PostgreSQL tests and the full suite above provide runtime evidence. Regression assertions verify validation correlation while preserving the original submission correlation.

## Security and Residual Risks

- `executive_viewer` can read published reports but cannot submit or validate reports; draft list/detail/export masking is enforced server-side.
- `operations_manager` is the only canonical role with `sourcing.manage`; platform admin has report submission permission but not executive validation permission, per the approved role matrix.
- The API returns stored snapshots and does not recalculate KPI values or access `sourcing` operational tables.
- Report retention remains undefined by SDD 004 and should be addressed before production retention periods are set.
- Alembic emitted its existing `path_separator` deprecation warning; no migration or test failed because of it.

## Commands

```powershell
$env:DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/bopf_test"
uv run alembic upgrade head

$env:BOPF_TEST_DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/bopf_test"
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run pytest -q
```

No commit or push was performed.
