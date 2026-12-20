# 005 — Tasks

**Parent spec:** [`spec.md`](spec.md) · **Plan:** [`plan.md`](plan.md)  
**Status:** **Approved** 2026-12-20

- [ ] **1.1** Implement pure `evaluation/llm/metrics.py` (Macro-F1, per-class P&R, confusion matrix, field exact match/F1, undefined-division guards, latency p50/p95, cost/1k).
- [ ] **1.2** Implement `evaluation/llm/evaluate_ai.py` (split-leakage guard, missing-key fail-closed, `003` classification/extraction/entity-res/injection evaluation, `004` narrative grounding evaluation, JSON/MD summary renderer without raw payloads).
- [ ] **1.3** Add `tests/test_llm_evaluation.py` covering metric math, split-leakage rejection, missing-key fail-closed, fake-mode provenance stamp, report schema, and zero `mlflow`/`langchain` imports.
- [ ] **1.4** Execute held-out evaluation once against the D-02 qualified provider (following `D-10` Option A or B as ratified) and commit summary reports to `evaluation/llm/reports/`.
- [ ] **1.5** Run `ruff format --check`, `ruff check`, `mypy src tests`, `pytest`; file `verification/005_llm_evaluation_verification.md`.
