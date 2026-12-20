# 002 — Synthetic Supplier Communication Corpus

**Phase:** M5 — AI Intelligence  
**Status:** **Approved** 2026-12-20 (decisions `D-04`, `D-04.1` approved 2026-12-18)  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Execution stage:** Stage 1 (runs before Stage 3 so `dev` split feeds the D-02 probe)  
**Governing requirements:** Roadmap M5 dependency & exit #1 · PRD FR-ING-08, FR-AI-06/09/10, NFR-DAT-04/05 · INV-006, INV-014

---

## 1. Purpose & Scope

Generate a deterministic, clearly synthetic, English-only supplier communication corpus anchored to M4's `synthetic-m4-reference` entity keys (`data/synthetic/manifest.json`) to support D-02 provider qualification, `003` development/entity-resolution/injection testing, and `005` held-out evaluation.

**Included:** Stdlib-only deterministic generator, committed `manifest.json` (seed, parameters hash, counts, split IDs, ground-truth labels, injection tags), `README.md` (regeneration & limitations), `.gitignore` rule for generated message files.

**Excluded:** Real supplier emails, non-English messages (MVP limitation), file attachments (PDF/DOCX), database writes, LLM calls, any `src/` or migration change.

## 2. Functional Requirements (EARS)

- **FR-CC-01** — Given fixed seed and parameters, the generator shall emit byte-identical messages and manifest without reading wall clock, network, or database state.
- **FR-CC-02** — The corpus shall generate 240–300 English plain-text supplier email envelopes (`external_message_id`, `received_at`, `sender_identifier`, `subject`, `body`, `source_id = "synthetic_communications"`, `data_origin = "synthetic"`), visibly marked synthetic in identifiers (`SYN-MSG-*`).
- **FR-CC-03** — Every valid entity reference shall come from M4's committed `data/synthetic/manifest.json` (or generated CSV keys from seed `20261214`); intentionally `UNRESOLVED`, `AMBIGUOUS`, `MISSING_REFERENCE`, and `SUPPLIER_MISMATCH` cases shall be explicitly labeled in the manifest.
- **FR-CC-04** — Messages shall cover all 8 closed D-06 intent classes (`delivery_delay`, `delivery_confirmation`, `shipment_update`, `price_change_or_quotation`, `quantity_discrepancy`, `po_clarification_request`, `general_inquiry`, `other_unknown`), realistic formatting noise (signatures, quoted thread lines, varied date/currency styles, minor typos), and conflicting numeric mentions.
- **FR-CC-05** — The corpus shall include 15–20 adversarial prompt-injection messages attempting to override classification, suppress review routing, claim approval authority, spoof KPI/price values, or extract system instructions; each carries `is_prompt_injection = true` and `attack_category` in the manifest only.
- **FR-CC-06** — The manifest shall assign every message deterministically to exactly one split: `dev` (~30%, used for prompt design & D-02 probe) or `eval` (~70%, held out strictly for `005`). Zero `external_message_id` or normalized body hash overlap is permitted between splits.
- **FR-CC-07** — Ground-truth labels (`intent`, `urgency`, extracted dates/quantities/prices/doc refs, expected `entity_resolution` outcomes, `expected_requires_review`, injection tags) shall live **only** in `manifest.json`, never in message bodies or operational tables.

## 3. Acceptance Criteria

- **AC-01** — Two generator runs produce byte-identical JSONL and manifest; changing `--seed` changes `parameters_hash`.
- **AC-02** — Message count is in `[240, 300]`, every intent class is represented in both `dev` and `eval`, and 15–20 adversarial injection cases exist.
- **AC-03** — Zero overlap between `dev` and `eval` IDs and content hashes.
- **AC-04** — Every non-edge-case business key resolves to M4 `synthetic-m4-reference`; every synthetic envelope carries `source_id = "synthetic_communications"` and `data_origin = "synthetic"`.
- **AC-05** — Generated files are gitignored; only `generator.py`, `README.md`, and `manifest.json` are tracked; zero `src/` or migration changes.
