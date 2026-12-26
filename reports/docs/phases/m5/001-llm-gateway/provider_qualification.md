# D-02 Provider Qualification — Gemini (`gemini-3.8-flash`)

**Date:** 2026-12-25
**Status:** **Ratified conditionally 2026-12-25** by Human Project Owner — Google Gemini `gemini-3.8-flash` via direct `httpx` REST (D-02.1 Option A), conditional on quota-adequate tier before Stage 6 (see Recommendation)
**Candidate:** Google Gemini only (owner decision 2026-12-25; D-02 allows at most two)
**Model:** `gemini-3.8-flash` (exact ID pinned; verified present via authenticated `GET /v1beta/models` listing)
**Transport:** Direct `httpx` REST to classic `v1beta` `generateContent` structured output (`responseMimeType: application/json` + `responseSchema`) — implements D-02.1 Option A; no SDK, no hidden retries
**Budget authorized:** $0.50 hard cap per run (owner decision 2026-12-25)

## Method

- Probe: `probe.py` in this directory — Core `LlmGateway` + Gemini adapter over `002` **dev** split only (25 messages + injection cases, 26 planned calls; zero `eval` items).
- Probe schema: flat classification output (`intent` closed enum, `referenced_po_numbers`, `referenced_quote_numbers`), `temperature 0`, `maxOutputTokens 512` (run 2), `thinkingBudget 0` (run 2+).
- Pricing verified live from Google AI Studio docs at probe time: `gemini-3.8-flash` **$0.75 / 1M input, $3.75 / 1M output through 2026-12-31** (then $1.50 / $7.50). `pricing_version`: `google-ai-studio-gemini-3.8-flash-2026-12-25`.
- Data terms: synthetic messages only; no real supplier data sent. Retention/training terms of the account's tier were not separately verified — **open item for ratification** (confirm paid-tier zero-training/retention terms before any real-data use; M5 remains synthetic-only regardless).

## Results

### Run 1 (2026-12-25, no thinking-budget control, no probe retry)

| Measure | Result |
|---|---|
| Attempted / succeeded | 26 / 2 |
| Schema-valid rate (completed calls) | 2/2 (100% of completions) |
| Intent accuracy (completed calls) | 2/2 correct |
| Failures | timeout 14, rate_limited 5, provider_unavailable 5 — all transient, correctly classified |
| Tokens (completed) | 208 in / 69 out |
| Estimated cost (completed) | $0.000415 |

Note: run 1 initially failed 26/26 with `provider_rejected` because the classic API rejects `additionalProperties`/`title` in `responseSchema` (400 INVALID_ARGUMENT) — sanitizer fixed and covered by unit test; the $0.000415 run above is the post-fix run.

### Run 2 (thinkingBudget 0, 1 probe-level transient retry, 2s spacing)

| Measure | Result |
|---|---|
| Attempted / succeeded | 26 / 0 |
| Failures (final outcome per message) | rate_limited 20, timeout 5, provider_unavailable 1 — all transient |
| Latency | rate-limit responses <1s; timeouts ~130–160s (provider queueing) |

### Interpretation

- **When the provider responds, structured output works**: every completed live call (2/2) passed strict Pydantic validation and produced the gold intent.
- **Availability on the current (free-tier) key is the binding constraint**: burst/queue throttling dominates. Failures are exclusively transient-classified, which the production worker retry loop (`30s → 120s → 480s`, max 3) is designed to absorb; the gateway's zero-retry + classification behavior behaved correctly throughout.
-thinkingBudget 0 did not materially change throttling (run 2 worse due to accumulated rate-limit state), so latency here is quota-driven, not reasoning-driven.

## Recommendation — ratified conditionally 2026-12-25

**Decision:** **Google Gemini (`gemini-3.8-flash`) via direct `httpx` REST (D-02.1 Option A)** is the single M5 provider, conditional on:

1. Moving to a quota-adequate (paid) tier before Stage 6 held-out evaluation — free-tier limits make a 179-message eval run impractical.
2. Confirming account data-retention/zero-training terms in the qualification record before any non-synthetic use (M5 stays synthetic-only).
3. Re-pinning pricing on/after 2027-01-01 ($1.50/$7.50) in `LLM_*` settings; prices are config, never hard-coded.

Ratification recorded 2026-12-25; conditions tracked as Stage 6 entry requirements (quota tier + terms confirmation + repricing on/after 2027-01-01).

## Machine evidence

- `probe_results.json` (run 2 summary; run 1 summary in git history of the probe output file / session log)
- Mocked-transport contract tests: `tests/test_core_llm_adapter.py` (200/429/5xx/timeout/401/403/404/refusal/missing-key)
- Execution metadata: gateway emits one metadata-only `llm_execution` log event per attempt (observed live). DB recording via `LlmExecutionStore` is proven by Stage 2 PG tests and a post-run diagnostic insert; run 1 inserts failed on a local port misconfiguration (`.env` DB_PORT 5432 vs Compose 5433) and run 2 inserts were lost when the Docker daemon died mid-run — probe `--database-url` now pins the correct URL. No probe evidence depends on DB rows.
