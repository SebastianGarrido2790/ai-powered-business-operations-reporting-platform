# 001 — Tasks

**Parent spec:** [`spec.md`](spec.md) · **Plan:** [`plan.md`](plan.md)  
**Status:** **Approved** 2026-12-20

## Part A — Stage 2 (Core, Store, Redaction, Boundaries)

- [x] **1.1** Define `src/app/core/llm/types.py` and `errors.py` (strict immutable models, `LLM_*` settings, normalized permanent/transient errors).
- [x] **1.2** Implement `gateway.py` (`LlmClient` protocol, `LlmGateway` input cap, strict Pydantic parse, cost calculator, metadata-only logs, `0` retries) and `fake.py`.
- [x] **1.3** Extend `src/app/core/logging/filters.py` `SENSITIVE_FIELD_NAMES` (`prompt`, `systemprompt`, `completion`, `rawmessage`, `messagebody`, `suppliermessage`, `responsetext`, `rawresponse`, `llmoutput`) and update `tests/test_logging.py`.
- [x] **1.4** Add migration `0010_platform_llm_executions.py` and `src/app/core/llm/store.py` (append-only `LlmExecutionStore`). Update `.env.example` with blank placeholders.
- [x] **1.5** If approved in `D-01`, remove `langchain`/`langgraph` from `pyproject.toml` `llm` extra and run `uv lock`.
- [x] **1.6** Add unit, migration round-trip, and AST import-boundary tests (`test_core_llm.py`, `test_core_llm_migration.py`, `test_core_llm_boundaries.py`).
- [x] **1.7** Run `ruff format --check`, `ruff check`, `mypy src tests`, `pytest`; file `verification/001a_llm_gateway_core_verification.md`.

## Part B — Stage 3 (D-02 Qualification & Single Live Adapter)

- [x] **2.1** Verify authorized probe API key(s) in local `.env` and bounded spend cap; run probe script on `002`'s dev split (≤2 candidate models, zero held-out items).
- [x] **2.2** Publish `provider_qualification.md` (model IDs, current pricing, retention/zero-training terms, schema compliance, accuracy, latency, USD/1k cost, injection behavior) and obtain human ratification of `D-02`/`D-02.1`.
- [x] **2.3** Implement the single ratified adapter under `src/app/core/llm/adapters/` (`httpx` default per `D-02.1`; zero hidden retries; fail closed on missing key; sanitized errors).
- [x] **2.4** Add mocked-transport contract tests (`test_core_llm_adapter.py`) covering `200`, `429`, `5xx`, timeout, `401`, refusal, malformed JSON, and key absence.
- [x] **2.5** Run one opt-in manual smoke call recording metadata only in `platform.llm_executions`; run Ruff, Mypy strict, Pytest; file `verification/001b_provider_adapter_verification.md`.
