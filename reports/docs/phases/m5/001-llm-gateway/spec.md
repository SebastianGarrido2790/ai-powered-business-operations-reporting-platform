# 001 — Provider-Neutral LLM Gateway & Execution Store

**Phase:** M5 — AI Intelligence  
**Status:** **Approved** 2026-12-20 (decisions `D-01`, `D-01.1`, `D-01.2`, `D-02`, `D-02.1`, `D-03`, `D-09` approved 2026-12-18; `D-02` provider ratified in Stage 3)  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Execution stage(s):** Stage 2 (Part A: Core + fake + `0010` + redaction) · Stage 3 (Part B: D-02 probe + single live adapter)  
**Governing requirements:** PRD PF-08, FR-AI-03, NFR-OBS-03/04, NFR-SEC-03/06 · ADR-003, ADR-008, ADR-012 · INV-002, INV-003, INV-006, INV-008, INV-011, INV-014, INV-015, INV-016, INV-017

---

## 1. Purpose & Scope

Establish a minimal, domain-neutral LLM gateway in Platform Core (`src/app/core/llm/`), metadata-only execution/cost tracking in PostgreSQL (`platform.llm_executions`), defense-in-depth prompt/body redaction in structured logs, and — after D-02 qualification — **one** real provider adapter.

**Included:** `LlmClient` protocol, typed request/response/usage/error contracts, strict Pydantic structured-output validation, timeout/input-cap/output-token enforcement, deterministic `FakeLlmClient`, `platform.llm_executions` (`0010`), `core/logging/filters.py` redaction extension, D-02 qualification probe + report, single live adapter.

**Excluded:** Sourcing prompts, taxonomy, domain schemas, multi-provider routing/failover, LangChain/LangGraph orchestration, streaming, caching, tool calling, DB-stored prompts, live calls in CI.

## 2. Functional Requirements (EARS)

- **FR-LG-01** — The gateway shall expose a domain-neutral `LlmClient` protocol accepting `LlmRequest` (task label, system instruction, delimited untrusted user data, target Pydantic `BaseModel`, `prompt_version`, `schema_version`, token/timeout limits, `correlation_id`, `module_id`, `job_id`) and returning `LlmResponse[T]` with validated output and `LlmUsage`.
- **FR-LG-02** — The gateway shall validate every model response strictly against the target Pydantic schema (`extra="forbid"`) and reject malformed JSON or schema violations as permanent `LlmValidationError` with zero silent coercion or repair retries.
- **FR-LG-03** — When input length exceeds `max_input_chars`, the gateway shall fail closed with `LlmInputLimitError` (permanent) before invoking the provider — never silently truncating content.
- **FR-LG-04** — The gateway shall classify errors deterministically into permanent (invalid credentials/config, model not found, input limit, safety refusal, malformed/invalid schema) vs. transient (HTTP `429`, `5xx`, network timeout/reset) and perform `0` in-call retries (leaving bounded retries to the durable worker backoff `30s → 120s → 480s`).
- **FR-LG-05** — Every execution attempt (succeeded or failed) shall append one metadata-only row to `platform.llm_executions` (`execution_id`, `provider`, `model_id`, `task_name`, `module_id`, `job_id`, `correlation_id`, `prompt_version`, `schema_version`, `pricing_version`, `input_tokens`, `output_tokens`, `estimated_cost_usd`, `latency_ms`, `outcome`, `error_code`, `created_at`). No raw prompts, message bodies, completions, or secrets may be stored.
- **FR-LG-06** — The gateway shall read provider API keys strictly from environment variables (never YAML, source, or API payloads) and fail closed when missing in live mode.
- **FR-LG-07** — `src/app/core/logging/filters.py` shall redact prompt, system-prompt, completion, message-body, supplier-message, raw-response, and LLM-output keys recursively, and callers shall log metadata only.
- **FR-LG-08** — `app.core.llm` shall contain zero Sourcing imports; API routers and request-path modules shall never import `app.core.llm.adapters`.
- **FR-LG-09** — Stage 3 shall qualify at most two candidate models on `002`'s dev split, file `provider_qualification.md`, and implement exactly one live adapter only after D-02/D-02.1 ratification.

## 3. Data Contract — `platform.llm_executions` (`0010`)

Additive migration `0010_platform_llm_executions` revising `0009_sourcing_anomaly_signals`:

- Append-only table in `platform` schema; PK `execution_id` UUID; FK `job_id` → `platform.jobs(id)` nullable (`ON DELETE RESTRICT`).
- Checks: `outcome IN ('SUCCEEDED', 'FAILED')`, `latency_ms >= 0`, `input_tokens IS NULL OR input_tokens >= 0`, `output_tokens IS NULL OR output_tokens >= 0`, `estimated_cost_usd IS NULL OR estimated_cost_usd >= 0` (`Numeric(12, 6)`), non-blank `provider`, `model_id`, `task_name`, `module_id`, `prompt_version`, `schema_version`.
- Index on `(module_id, created_at DESC)` and `(job_id)`.
- Reversible downgrade drops only `platform.llm_executions`.

## 4. Acceptance Criteria

- **AC-01** — Valid structured response passes Pydantic validation, returns `LlmResponse[T]`, and persists one `SUCCEEDED` row in `platform.llm_executions`.
- **AC-02** — Malformed JSON, extra key, or missing required field raises permanent `LlmValidationError` and persists one `FAILED` row with sanitized `error_code`.
- **AC-03** — Oversized input raises permanent `LlmInputLimitError` without calling the provider.
- **AC-04** — HTTP `429`/5xx/timeout maps to transient error; `401`/`403`/refusal maps to permanent error; `0` gateway-level retries execute.
- **AC-05** — `0010` upgrades from `0009` and downgrades cleanly; schema contains zero prompt/body/completion/secret columns.
- **AC-06** — Redaction test proves nested prompt/message-body/completion/API-key fields emit `[REDACTED]`.
- **AC-07** — AST/import tests prove zero Sourcing imports in `core/llm/`, zero adapter imports in API routers, and zero `langchain`/`langgraph` imports in `src/`.
- **AC-08** — Stage 3: `provider_qualification.md` records live schema compliance, accuracy, latency, post-2026-12-31 pricing, data-retention terms, and adversarial probe outcomes; single adapter passes mocked-transport tests; missing key fails closed.
