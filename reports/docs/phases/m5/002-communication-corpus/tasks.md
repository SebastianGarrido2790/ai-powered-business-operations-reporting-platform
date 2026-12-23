# 002 — Tasks

**Parent spec:** [`spec.md`](spec.md) · **Plan:** [`plan.md`](plan.md)  
**Status:** **Approved** 2026-12-20

- [x] **1.1** Add `data/synthetic/communications/generated/` ignore rule to `.gitignore`.
- [x] **1.2** Implement `data/synthetic/communications/generator.py` (8 intent classes, realistic noise, edge cases for `MISSING_REFERENCE`/`UNRESOLVED`/`AMBIGUOUS`/`SUPPLIER_MISMATCH`, 15–20 adversarial prompt-injection templates, stratified 30/70 split, atomic writer, `--verify-determinism`).
- [x] **1.3** Generate reference corpus and commit `manifest.json` and `README.md` (explicit synthetic, English-only, no-attachments limitations).
- [x] **1.4** Add `tests/test_synthetic_communications.py` asserting byte-identical regeneration, seed hash sensitivity, counts/class coverage, zero dev/eval overlap, M4 key parity, injection presence, and `data_origin = "synthetic"`.
- [x] **1.5** Run `ruff format --check`, `ruff check`, `mypy src tests`, `pytest`; verify zero `src/` or migration changes; file `verification/002_communication_corpus_verification.md`.
