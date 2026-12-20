# 005 — Implementation Plan

**Parent spec:** [`spec.md`](spec.md) · **Execution stage:** 6  
**Status:** **Approved** 2026-12-20

## 1. Proposed File Layout

- `evaluation/llm/evaluate_ai.py` — offline CLI (`--mode live|fake`, `--split eval|dev`, `--corpus-manifest`, `--corpus-file`, `--output-dir`), mirroring `evaluation/ml/evaluate_anomalies.py`
- `evaluation/llm/metrics.py` — pure, stdlib-only metric functions (Macro-F1, per-class P&R, confusion matrix, field exact match/F1, percentile latency, cost/1k)
- `evaluation/llm/reports/` — committed `<run_id>.json` and `<run_id>.md` summary reports (no raw sensitive payloads)
- Test: `tests/test_llm_evaluation.py` (deterministic fake adapter only; never calls live provider)

## 2. Evaluation Discipline

- Under `D-10` Option A, evaluate `eval` split once against frozen provisional targets (`0.85` / `0.90`) plus hard safety gates (`100%` / `0%`).
- Under `D-10` Option B, run `--split dev` once to record baseline error modes, freeze numeric thresholds in `implementation_plan.md`, then run `--split eval` once.
- Narrative grounding evaluation uses at least 2 representative M3/M4-derived report fact sheets (1 with M4 anomalies included, 1 with `unavailable`).

## 3. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Division by zero on empty class/field | Explicit `None` / `0.0` documented behavior matching M4 `undefined_metric` discipline |
| Accidental raw message dump in report | Emit IDs, class labels, field names, and aggregate counts only; test output schema |
| Runner silently hits live API during `pytest` | Default tests pass `FakeLlmClient` and assert live mode fails closed without explicit env key + flag |
