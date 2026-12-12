# M3 Stage 4 Verification: Reporting Foundation & Report Generation

**SDD:** `004-reporting-foundation-and-generation`  
**Date:** 2026-12-02  
**Status:** Passed 2026-12-02; implementation and final verification passed; committed (`e17b747`–`d71a86d`).  
**Database:** PostgreSQL 16.15, local `bopf_test` on `127.0.0.1:5433`; Alembic head `0007_sourcing_reports`.

## Delivered

- Domain-neutral `app.core.reporting` types with zero Sourcing/database imports.
- Migration `0007_sourcing_reports`: report runs, idempotency/revision constraints, snapshot immutability trigger, BI view, and view-only reader grant.
- Approved Stage 4 snapshot extension: analytics validation and supplier reconciliation statuses, period-addressable quarantine rows, `reporting_inputs_complete`, and optional on-demand supplier scope.
- Atomic report/job submission, four asynchronous report types, immutable completed snapshots, executive validation transition, and deterministic JSON/CSV exports.
- Period-aware supplier delivery rollups reuse stored SDD 002-derived values. The Stage 3 projection was corrected to scope those helper-derived values to each reporting period.
- No HTTP routes, FastAPI dependencies, manifest changes, module permission changes, LLM calls, or narrative generation. `narrative` remains SQL `NULL`.

## Approved Scope Amendments

On 2026-12-02, the project owner approved:

1. Extending the Stage 3 snapshot with source validation/reconciliation status and quarantined-record timestamps so reports use cutoff-consistent data rather than mutable `sourcing` state.
2. Optional supplier scope for on-demand reports. Supplier KPI/performance/SLA rows are filtered to that supplier; period-wide operational risk and evidence are labeled global.

These amendments are recorded in SDD 003 §4.2 and SDD 004 spec, plan, and tasks.

## Verification

| Check | Result |
|---|---|
| `uv run ruff format --check .` | **378 files already formatted** |
| `uv run ruff check .` | **All checks passed** |
| `uv run mypy src tests` | **Success, no issues in 254 source files** |
| Targeted PostgreSQL reporting/analytics suite | **83 passed**, including migrations, source-link context, lineage, deterministic order, scope, publication, immutability, and CSV safety |
| Final `uv run pytest -q` with PostgreSQL | **1080 passed, 1 deselected**, 43 warnings; coverage **93.56%** (127.07 s) |
| 100k analytics refresh qualification after snapshot extension | **1 passed** on PostgreSQL 16.15 |
| Migration round-trip | `0007` downgraded to `0006_analytics_sourcing_schema`, then upgraded to head; migration tests passed |

### 100k refresh regression gate

The Stage 3 qualification was rerun after adding report inputs:

- Exactly 100,000 curated rows across all five entity types.
- Refresh with continuous BI-view probes and concurrent ingestion: **77.599 s**, under the 240 s budget.
- Slowest BI view read: **0.3706 s**, under the 2 s limit.
- Concurrent ingestion overlapped and committed without deadlock.
- The aspirational 60 s target was missed. The formal 240 s budget and 2 s read criteria passed, so M3-D04.1 remains confirmed.
- Query plans, row counts, and individual view latencies are emitted by the qualification test.

## Independent Review

A fresh-context review initially identified missing cross-period link context, aggregate catalog lineage/order issues, CSV formula injection, fixture cleanup problems, and absent supplier reconciliation data. These were corrected and regression tests added. A second review returned **PASS WITH LIMITATIONS** with no new high-severity finding. Its environment did not have `BOPF_TEST_DATABASE_URL`, so its own PostgreSQL checks were unavailable; the targeted and full PostgreSQL test runs above provide that runtime evidence.

## Security and Residual Risks

- `PublicationService` records the validator identity and transition time. SDD 005 enforces object-level authorization and supplies the authenticated identity. Migration `0008` adds a separate durable validation correlation ID without overwriting the submission correlation.
- `bopf_bi_reader` can read contract views, including completed non-draft reports; it has no grant on report base tables or the internal quarantine snapshot.
- Reports retain supplier/business identifiers and opaque submitter/validator identity subjects. A report retention policy is not defined by SDD 004 and remains an operational governance item.
- Alembic emits its existing `path_separator` deprecation warning. No migration or test failed because of it.

## Commands

```powershell
$env:DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/bopf_test"
uv run alembic downgrade 0006_analytics_sourcing_schema
uv run alembic upgrade head

$env:BOPF_TEST_DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/bopf_test"
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run pytest -q
uv run pytest tests/test_sourcing_analytics_qualification.py -m qualification -q --no-cov -s
```

No commit or push was performed.
