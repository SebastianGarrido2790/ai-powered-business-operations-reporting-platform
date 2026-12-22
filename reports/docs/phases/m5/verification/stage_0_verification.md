# M5 Stage 0 — Pre-Implementation Verification

**Date:** 2026-12-22
**HEAD:** `9444c65` on `main` (working tree clean before Stage 0 evidence)
**Gate:** Clean baseline, tooling, PG 16 at `0009`, ratified decisions/SDDs, execution authorization — **PASS**

## Tooling and quality gates

| Check | Command | Result |
|---|---|---|
| Lockfile | `uv lock --check` | Pass (195 packages resolved) |
| Format | `uv run ruff format --check .` | Pass (497 files already formatted) |
| Lint | `uv run ruff check .` | Pass (all checks passed) |
| Types | `uv run mypy src tests` | Pass (317 source files, no issues) |
| Tests (PG) | `uv run pytest -q` with `BOPF_TEST_DATABASE_URL` → disposable/local PG 16 `bopf_test` | **1720 passed, 1 deselected (`qualification`), 94.24% coverage** — exact M4 baseline |

Notes on test execution:

- Without `BOPF_TEST_DATABASE_URL`, 1387 passed / 331 skipped / 2 fixture errors (local env only; CI provides the variable).
- Against the shared dev database, concurrent api/worker containers interfere; against a disposable database with a mismatched name, 1 pre-existing e2e test fails because it hardcodes database `bopf_test` (`tests/test_sourcing_acceptance_e2e.py:162`). Against `bopf_test`, the full suite is clean (1720 passed). The disposable `bopf_stage0_test` database was dropped after use.

## Database (PostgreSQL 16)

- Docker Compose `db` service healthy (`postgres:16-alpine`, loopback `127.0.0.1:5433`).
- Alembic head: `0009_sourcing_anomaly_signals` (the local dev DB was at `0008` on first inspection and was upgraded to head by the test fixture's migration run).
- No M5 objects present: `platform.llm_executions`, `sourcing.supplier_messages`, `sourcing.message_ai_assessments`, `analytics_sourcing.report_narratives` — none exist.
- M3 invariants intact on `analytics_sourcing.report_runs`: `ck_report_runs_narrative_null` present,
  `trg_report_runs_snapshot_immutable` present, `v_report_runs` exposes exactly 16 columns.

## Absence / hygiene checks

- `src/app/core/llm/` — absent.
- `sourcing.approve` in `src/app/core/security/permissions.py` — absent.
- `evaluation/llm/` — contains only `.gitkeep`.
- `.env` is untracked; `.env.example` contains no credential values (pattern scan clean).

## Approvals present

- `implementation_plan.md` Batch 1–3 decisions and all five features approved 2026-12-18 (`c7fccfa`).
- `execution_plan.md` approved and M5 execution authorized 2026-12-19 (`818284c`).
- SDD packages `001`–`005` each approved 2026-12-20 (`e0d3762`, `5c3f46d`, `df2d904`, `2dc0dc3`, `9444c65`).

## Gate disposition

Stage 0 **passes**. No production code, schema, or data was changed by Stage 0.
Next: Stage 1 (`002-communication-corpus`), preceded by the Practical Guide to AI Evaluation & Annotation.
