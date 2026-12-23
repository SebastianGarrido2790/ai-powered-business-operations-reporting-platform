# M5 Stage 2 — Core LLM Gateway, Execution Store & Redaction (`001` Part A) Verification

**Date:** 2026-12-22
**Gate:** `core/llm/` neutral contract + fake adapter, `filters.py` redaction, reversible `0010`, import-boundary tests; zero live provider dependency — **PASS**

## Deliverables

- `src/app/core/llm/` — `types.py` (strict frozen contracts, `LlmSettings` via `LLM_*` env, config-only pricing), `errors.py` (permanent/transient taxonomy, HTTP-status classifier), `gateway.py` (`LlmClient` protocol + `LlmGateway`: input cap fail-closed, 1 adapter call / 0 retries, strict Pydantic validation with sanitized errors, metadata-only logs, one execution row per attempt), `fake.py` (scripted `FakeLlmClient`), `store.py` (`platform.llm_executions` mirror + append-only `LlmExecutionStore`).
- `database/migrations/versions/0010_platform_llm_executions.py` — additive, revises `0009`; checks + `(module_id, created_at DESC)` and `(job_id)` indexes; downgrade drops only this table.
- `src/app/core/logging/filters.py` — redaction extended with prompt/system-prompt/completion/message-body/supplier-message/raw-response/LLM-output keys.
- `pyproject.toml`/`uv.lock` — `langchain`/`langgraph` removed from `llm` extra per approved D-01 (176 packages; transitive tree removed). `openai` retained in the optional extra pending Stage 3 D-02.1 ratification.
- `.env.example` — blank `LLM_*` placeholders only.
- Tests: `test_core_llm.py` (15), `test_core_llm_boundaries.py` (3, AST), `test_core_llm_migration.py` (4, PG), `test_logging.py` (+1 redaction test). Existing head-pinned migration suites updated to `0010` (platform-table/FK/truncate expectations include `llm_executions`).

## Evidence against acceptance criteria

| AC | Evidence |
|---|---|
| AC-01 valid response | Unit: typed output + usage + cost (10 in / 5 out @ $1/$2 per 1M = $0.000020) + `SUCCEEDED` record; PG: store persists rows with and without `job_id` |
| AC-02 malformed/extra/missing | Permanent `LlmValidationError`, sanitized locations only (no payload values), `FAILED` row with `error_code`; zero repair retries |
| AC-03 oversized input | `LlmInputLimitError` before provider call (`client.calls == []`), `FAILED` row |
| AC-04 classification | 429/5xx/timeout → transient; 401/403/404 → permanent (`error_for_http_status` + `timeout_error` unit tests); exactly 1 adapter call per invocation |
| AC-05 migration | Downgrade `0010 → 0009` removes only `llm_executions`; re-upgrade clean; exact 17-column set, zero payload/secret columns (PG test) |
| AC-06 redaction | Nested prompt/body/completion/raw-response/API-key fields → `[REDACTED]` (unit + logging tests) |
| AC-07 boundaries | AST: zero Sourcing imports in `core/llm`, zero `core.llm` imports in API layer, zero `langchain`/`langgraph` imports in `src/` |
| Startup safety | `LlmSettings` defaults unconfigured; live mode fails closed (`require_live_configuration`); no startup dependency on keys |

## Quality gates

- `ruff format --check .` pass (513 files); `ruff check .` pass; `mypy src tests` pass (327 files).
- Full PG16 suite: **1751 passed, 1 deselected, 94.31% coverage** (1728 Stage-1 baseline + 23 new).

## Notes / defects found and fixed during verification

- The new FK `llm_executions.job_id → platform.jobs` broke existing `TRUNCATE platform.jobs` test cleanup — conftest/persistence/M3-acceptance truncate lists now include `platform.llm_executions`.
- Alembic `env.py` `fileConfig` disables existing loggers; `test_core_llm_migration` runs earliest in suite order and silenced `test_correlation` log capture. Fixed by restoring logger `disabled` flags in that module's fixture teardown (bisect-verified).

## Deferred to Stage 3 (Part B)

D-02 qualification probe, provider ratification, single live adapter under `core/llm/adapters/`, mocked-transport adapter tests. No live provider code exists yet; CI remains secret-free.
