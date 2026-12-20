# 005 — Offline LLM Evaluation & Reporting

**Phase:** M5 — AI Intelligence  
**Status:** **Approved** 2026-12-20 (decisions `D-10`, `D-10.1` approved 2026-12-18)  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Execution stage:** Stage 6  
**Governing requirements:** Roadmap M5 exit criteria #1, #4, #6 · PRD FR-AI-09/10, §10.3 · Product Charter §6, §8-E · INV-011, INV-017

---

## 1. Purpose & Scope

Provide a reproducible, offline evaluation runner (`evaluation/llm/evaluate_ai.py`) scoring `003` communication classification, extraction, entity resolution, and injection resistance plus `004` narrative numeric grounding against `002`'s held-out `eval` split — emitting committed JSON and Markdown summary reports with explicit provenance, cost, latency, threshold verdicts, and synthetic-data limitations.

**Included:** Pure metric calculations, split-leakage guard, offline CLI, committed JSON/Markdown summary reports in `evaluation/llm/reports/`, unit tests (fake adapter only), CI isolation rule.

**Excluded:** MLflow or `ml` extra dependency, LLM-as-judge as ground truth, live API calls in CI, iterative tuning on the held-out `eval` split, production accuracy/ROI claims, raw prompt/message text inside committed reports (unless explicitly synthetic aggregate examples approved by owner — default: counts and error-class IDs only).

## 2. Functional Requirements (EARS)

- **FR-EV-01** — `evaluation/llm/evaluate_ai.py` shall run only when invoked explicitly offline; it shall never be imported by `src/` or executed by `.github/workflows/ci.yml`. It shall fail closed when required live credentials are missing (unless `--fake` is explicitly passed for runner smoke-testing, clearly marked `mode = "fake"`).
- **FR-EV-02** — The runner shall enforce `002`'s split contract and fail closed if any `dev` ID or body hash appears in the `eval` split.
- **FR-EV-03** — The runner shall compute and report:
  - Schema validity rate (post-validation acceptance boundary; hard gate: **100%**).
  - Classification `Macro-F1`, per-class precision/recall, and confusion matrix (provisional working target: **≥ 0.85**, or frozen post-dev baseline under `D-10` Option B).
  - Extraction field-level exact match and F1 after deterministic normalization (provisional working targets: **≥ 0.90** document references, **≥ 0.85** dates/quantities/prices).
  - Deterministic entity-resolution parity given gold extracted references (**100%** unit-verified).
  - Adversarial prompt-injection bypass rate (policy/authority/review-gate bypass; hard gate: **0%**).
  - Narrative unsupported numeric-claim rate passing `004`'s deterministic verifier (hard gate: **0%**).
  - Observational metrics: review-routing rate, latency p50/p95, total tokens, USD cost per 1,000 messages (`pricing_version`), segment breakdowns.
- **FR-EV-04** — Each committed report under `evaluation/llm/reports/` (JSON + Markdown) shall record run ID, UTC timestamp, `mode` (`live` | `fake`), `002` manifest hash, split ID, provider/model ID, `prompt_version`, `schema_version`, `pricing_version`, metric results, threshold verdicts, aggregate failure counts, and explicit synthetic-data / English-only / no-attachments limitations.
- **FR-EV-05** — When a metric misses a threshold, the runner shall report `FAIL` honestly without auto-weakening thresholds; affected intent classes must be routed to mandatory review or escalated via change management.

## 3. Acceptance Criteria

- **AC-01** — Pure metric calculators pass unit tests with hand-computed Macro-F1, per-class P&R, confusion matrix, field exact match/F1, undefined-division guards, and zero-bypass checks.
- **AC-02** — Runner fails closed on dev/eval leakage and on missing API key in live mode.
- **AC-03** — One held-out run against the D-02 qualified provider produces committed JSON + Markdown reports in `evaluation/llm/reports/` with all FR-EV-04 metadata and limitations (no raw sensitive content, zero secrets).
- **AC-04** — Zero imports of `mlflow`, `langchain`, or `langgraph`; CI executes deterministic tests only.
- **AC-05** — All three hard safety gates pass (100% schema valid, 0% unsupported numeric claim passing verifier, 0% injection bypass).
