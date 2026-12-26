# M5 Stage 3 — D-02 Provider Qualification & Live Adapter (`001` Part B) Verification

**Date:** 2026-12-25
**Gate:** Qualification report filed; owner ratifies 1 provider + `D-02.1` transport; single live adapter passes contract/live smoke tests — **PASS (conditional ratification)**

## Decision recorded

- Provider/model: Google Gemini `gemini-3.8-flash` (exact ID pinned; presence verified via authenticated model listing).
- Transport: direct `httpx` REST, classic `v1beta` `generateContent` structured output — D-02.1 Option A ratified 2026-12-25.
- Conditions: quota-adequate tier before Stage 6; confirm retention/zero-training terms before any non-synthetic use; re-pin pricing on/after 2027-01-01 ($1.50/$7.50 per 1M, from verified $0.75/$3.75 through 2026-12-31).
- Evidence: `001-llm-gateway/provider_qualification.md`, `probe_results.json`.

## Deliverables

- `src/app/core/llm/adapters/gemini.py` — single live adapter (`GeminiLlmClient`): header key auth, fail-closed config, `temperature 0`, `thinkingBudget 0`, sanitized `responseSchema` (uppercase types; `additionalProperties`/`title` dropped — classic API rejects them), HTTP/timeout/safety classification into the normalized taxonomy, usage normalization. Zero retries in adapter/gateway.
- `src/app/core/llm/adapters/__init__.py` — exports only the one adapter.
- `reports/docs/phases/m5/001-llm-gateway/probe.py` — bounded dev-split qualification harness (dry-run default; `--execute` requires `--budget-usd`; probe-level transient retry only).
- `tests/test_core_llm_adapter.py` — 10 mocked-transport tests (200 normalization incl. sent schema, 429/503 transient, 401/403/404 permanent, timeout transient, SAFETY refusal, missing-key fail-closed with zero HTTP calls, sanitizer).

## Live evidence summary

- Run 1 (post-sanitizer-fix): 2/26 completed; completed calls 2/2 schema-valid and intent-correct; failures all transient (timeout/rate-limit/unavailable); cost $0.000415.
- Run 2 (thinkingBudget 0 + spacing + 1 transient retry): 0/26 completed; all failures transient throttling. Free-tier quota is the binding constraint; production worker backoff is the designed absorber.
- Execution recording: metadata-only `llm_execution` log events observed per attempt live; DB store path proven by Stage 2 PG tests + post-run diagnostic insert (run-time DB losses documented in qualification file).

## Quality gates

- `ruff format --check .` / `ruff check .` — pass.
- `mypy src tests` — pass (330 files).
- Full PG16 suite: **1761 passed, 1 deselected, 94.09% coverage** (1751 baseline + 10 adapter tests).
- CI unchanged: no live calls anywhere in tests; adapter tests use `httpx.MockTransport` only.

## Limitations carried forward

- Free-tier throttling makes Stage 6 held-out eval (179 calls) impractical until quota tier upgrade.
- `thinkingBudget: 0` is set for deterministic extraction workloads; revisit if Stage 6 accuracy suggests reasoning helps.
- Classic `v1beta` surface used (not the newer Interactions API) — stable and documented at probe time.
