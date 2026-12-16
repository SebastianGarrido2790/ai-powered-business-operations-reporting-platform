# Synthetic sourcing history (M4)

Deterministic, clearly synthetic 18-month sourcing history used by M4 to test
detection infrastructure and to support the per-use-case data suitability
assessment that feeds the D-04 gate.

Governed by:

- **SDD `001-data-foundation`** — M4-D01 synthetic dataset, injected labelled
  anomalies, explicit limitations, existing ingestion path.
- **PRD NFR-DAT-05** — every record is visibly synthetic at every layer.
- **INV-006 / INV-009 / INV-010 / INV-014 / INV-017** — the manifest is
  evaluation ground truth, not an operational store; replay-safe; deterministic
  and traceable; no DVC, MLflow, or other new infrastructure.

## Files

| Path | Tracked | Purpose |
|---|---|---|
| `generator.py` | yes | Deterministic stdlib-only generator and CLI |
| `README.md` | yes | This document |
| `manifest.json` | yes | Committed ground truth: parameters, hash, counts, labels, edge cases, metrics |
| `generated/*.csv` | **no** (gitignored) | Regenerated CSV inputs for the five curated entities |

Generated CSVs are never committed. Only the generator, this README, and the
manifest are tracked.

## Parameters

| Parameter | Value |
|---|---|
| Seed | `20261214` |
| Data cutoff | `2026-11-30T23:59:00Z` |
| Horizon | 18 consecutive months ending at the cutoff |
| Suppliers | 12 across 3 categories (5 / 4 / 3) |
| Currencies | USD (dominant) and EUR (minority); no conversion |
| Anomaly rate | ~8% of eligible records per use case, independent per use case |
| Severity mix | 20% HIGH / 50% MEDIUM / 30% LOW per use case |
| Magnitude | alternating `strong` and `subtle` |

Volume bands (actual counts are recorded in the manifest):

| Entity | Band |
|---|---|
| supplier | 12 |
| requisition | 400–500 |
| quote | 520–660 |
| purchase order | 390–480 |
| delivery | 400–500 |

## Regeneration

The generator uses the Python standard library only. It never reads the
wall clock, the network, a database, or unseeded randomness.

```bash
python data/synthetic/generator.py \
  --output-dir data/synthetic/generated \
  --manifest data/synthetic/manifest.json
```

Optional flags: `--seed`, `--cutoff`, `--verify-determinism`.

`--verify-determinism` regenerates twice into temporary directories, asserts
byte-identical CSV and manifest output, then changes the seed and asserts the
parameters hash changes. It prints the parameters hash and exits non-zero on any
mismatch.

Identical parameters produce byte-identical files and manifest. Changing any
effective parameter changes the manifest hash. The manifest is published last,
after all CSVs are written atomically, so an interrupted run never presents a
partial dataset as complete.

## Output contract

Five CSV files, one per curated sourcing entity, all submitted under the
`synthetic_sourcing` source (see `config/sourcing/sources.yaml` and
`config/sourcing/validation.yaml`). Every row carries `data_origin=synthetic`;
every supplier code carries the `SYN-` prefix. The source is loaded in isolation
from `erp_master_data` so curated counts are not polluted.

Quote `lead_time_days` is not emitted. The validator accepts only true integers
for that target and CSV cells are strings, so mapping it would quarantine every
quote row. M4 derives lead time from delivery committed-vs-delivered dates.

## What the manifest contains

- `parameters` and `parameters_hash` (SHA-256 over canonical parameters JSON).
- Per-entity `counts`.
- Per-use-case `use_cases`: eligible counts (total, per supplier, per category),
  missing-input rate, variability, anomaly count/rate, severity and magnitude
  distribution, and normal/anomaly separability.
- `anomalies`: every labelled anomaly by stable business key, use case,
  severity, magnitude, and expected deviating metric.
- `edge_cases`: thin suppliers, inactive supplier, `INSUFFICIENT_DATA`
  combinations, missing dates, partial deliveries, cancelled PO, unlinked
  entities.

## Limitations

This is a reference fixture, not real history. Distributions are simplified
(fixed category base prices, synthetic lead times, no genuine supplier
behaviour), so absolute detection performance on it does not transfer to real
data. It exists to exercise the D-02 fallback/insufficient-data paths and to let
the project owner judge, per use case, whether ML work is justified. The
suitability assessment in
`reports/docs/phases/m4/001-data-foundation/data_suitability_assessment.md`
carries these limitations into its verdicts.
