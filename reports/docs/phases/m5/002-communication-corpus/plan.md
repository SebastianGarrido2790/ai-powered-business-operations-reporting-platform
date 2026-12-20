# 002 — Implementation Plan

**Parent spec:** [`spec.md`](spec.md) · **Execution stage:** 1  
**Status:** **Approved** 2026-12-20

## 1. Proposed File Layout

- `.gitignore` — ignore `data/synthetic/communications/generated/` (keep generator, `README.md`, `manifest.json` tracked)
- `data/synthetic/communications/`
  - `generator.py` — stdlib-only CLI (`--output-dir`, `--manifest`, `--seed`, `--verify-determinism`), mirroring `data/synthetic/generator.py`
  - `README.md` — parameters, regeneration command, output contract, explicit limitations (English-only, templated synthetic prose, no attachments, no production accuracy claim)
  - `manifest.json` — committed metadata, `parameters_hash`, split counts, ground-truth labels, edge-case & injection registry
  - `generated/messages.jsonl` — gitignored output
- Test: `tests/test_synthetic_communications.py`

## 2. Corpus Design

- Read `SYN-SUP-*`, `SYN-PO-*`, `SYN-QTN-*`, `SYN-DLV-*` keys deterministically from M4's generator output (no DB needed; reuse `data/synthetic/generator.py` constants/manifest or import its key list deterministically).
- Stratified 30/70 split across intent classes, edge cases, and injection categories so both `dev` and `eval` cover every category.
- Atomic write: write `messages.jsonl` via temp file + rename, publish `manifest.json` last.

## 3. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| Templated text makes eval trivially 100% | Vary phrasing templates, greetings, signatures, quoted replies, date formats (`ISO`, `US`, `written`), currency symbols/codes, and conflicting numbers |
| Prompt leakage between `dev` and `eval` | Hash-check zero ID and normalized-body overlap in tests and enforce split guard in `005` |
| Keys drift from M4 dataset | Validate every non-synthetic-missing reference key against M4 `synthetic-m4-reference` at generation time |
