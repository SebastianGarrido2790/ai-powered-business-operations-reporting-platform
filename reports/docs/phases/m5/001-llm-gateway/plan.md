# 001 — Implementation Plan

**Parent spec:** [`spec.md`](spec.md) · **Execution stages:** 2 (Part A), 3 (Part B)  
**Status:** **Approved** 2026-12-20

## 1. Proposed File Layout

- `src/app/core/llm/`
  - `__init__.py` — public domain-neutral exports (no adapter auto-import)
  - `types.py` — `LlmRequest`, `LlmResponse`, `LlmUsage`, `LlmExecutionRecord`, `LlmPricing`, `LlmSettings` (env prefix `LLM_`)
  - `errors.py` — `LlmError` hierarchy (`LlmTransientError`, `LlmPermanentError`, `LlmValidationError`, `LlmInputLimitError`, `LlmConfigurationError`, `LlmSafetyRefusalError`)
  - `gateway.py` — `LlmClient` protocol + `LlmGateway` wrapper (input cap, timeout, Pydantic strict parse, cost estimate, `LlmExecutionStore` write, metadata-only structured logs)
  - `fake.py` — deterministic `FakeLlmClient` (scripted responses, failures, call capture for tests)
  - `store.py` — SQLAlchemy Core mirror + append-only `LlmExecutionStore` (`platform.llm_executions`)
  - `adapters/` — **empty in Stage 2**; Stage 3 adds exactly one ratified provider adapter module (e.g., `openai_adapter.py` or `gemini_adapter.py` over `httpx` per `D-02.1`)
- `database/migrations/versions/0010_platform_llm_executions.py`
- `src/app/core/logging/filters.py` — extend `SENSITIVE_FIELD_NAMES`
- `.env.example` — commented placeholder `LLM_*` variables (zero real keys)
- `pyproject.toml` / `uv.lock` — remove `langchain`/`langgraph` from `llm` extra only if explicitly approved in `D-01`
- `reports/docs/phases/m5/001-llm-gateway/provider_qualification.md` — created in Stage 3
- Tests: `tests/test_core_llm.py`, `tests/test_core_llm_migration.py`, `tests/test_core_llm_boundaries.py`, `tests/test_core_llm_adapter.py` (Stage 3), extend `tests/test_logging.py`

## 2. Design Decisions Preserved

- **No hidden retries:** Adapter configures zero SDK/HTTP retries; worker owns retry scheduling (`30s → 120s → 480s`).
- **Config-driven pricing:** Cost estimation reads configured per-1M input/output token rates + `pricing_version` tag (`None` if unconfigured — never invent hard-coded prices).
- **Zero transaction coupling:** Provider HTTP call executes outside any open DB transaction; `LlmExecutionStore.record()` opens a short independent transaction after completion/failure.
- **No startup failure when unconfigured:** Platform startup succeeds without an API key; live invocation fails closed with `LlmConfigurationError` (so CI and non-AI routes remain unaffected).

## 3. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Adapter leaks vendor schema/types into Sourcing | Protocol returns normalized JSON text/dict + `LlmUsage`; `LlmGateway` validates Pydantic model |
| Secrets or raw body leaked in provider error messages | Strip response body/headers before constructing `LlmError` and log metadata only |
| `0010` FK breaks standalone gateway unit tests | `job_id` nullable; integration test exercises both `None` and real `platform.jobs` row |
