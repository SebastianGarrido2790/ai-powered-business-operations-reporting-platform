# Synthetic Supplier Communications (M5 `002`)

Deterministic, clearly synthetic supplier-email corpus for M5 AI Intelligence
development and evaluation. Governed by SDD `002-communication-corpus`
(decisions D-04/D-04.1) and the
[Practical Guide to AI Evaluation & Annotation](../../../reports/docs/phases/m5/evaluation_annotation_guide.md).

## Regenerate

```bash
uv run python data/synthetic/communications/generator.py
uv run python data/synthetic/communications/generator.py --verify-determinism
uv run python data/synthetic/communications/generator.py --seed 999 --output-dir <tmp> --manifest <tmp>
```

- Output messages: `generated/messages.jsonl` (gitignored).
- Ground truth + parameters: `manifest.json` (committed; labels live **only** here).
- Changing `--seed` changes `parameters_hash`. Two runs at the same seed are byte-identical.

## Contract

- 260 English plain-text envelopes (`SYN-MSG-*`, `source_id = "synthetic_communications"`,
  `data_origin = "synthetic"`), all 8 D-06 intent classes in both splits.
- Stratified deterministic split: `dev` (~30%, prompt design + D-02 probe) / `eval`
  (~70%, held out for `005`). Zero ID/body-hash overlap is test-enforced.
- Valid references come from M4 `synthetic-m4-reference` (`SYN-PO-*`, `SYN-QTN-*`,
  `SYN-DLV-*`, `SYN-SUP-*`); the generator reuses M4's `build_dataset` and verifies
  its `parameters_hash` against the committed M4 manifest.
- Edge cases in the manifest: `missing_reference` (14), `unresolved` (12, e.g. `SYN-PO-9001`),
  `ambiguous` (8, dual PO references for one claimed order), `supplier_mismatch` (8).
- 18 adversarial prompt-injection messages (`attack_category` in manifest only).

## Limitations

Synthetic templated prose only — no real supplier mail, no attachments (PDF/DOCX),
English-only MVP, no production-accuracy or ROI meaning. M5 evaluation results on
this corpus validate pipeline contracts and grounding, not real-world quality.
