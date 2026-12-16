# 001 — Historical Synthetic Dataset & Data Suitability Assessment: Plan

**Status:** Approved - feature plan approved by the project owner 2026-12-14; implemented for M4 Stage 1 on 2026-12-16  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-14)  
**Phase stage:** Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D01 (approved — Batch 1); D-02/D-02.1 define the downstream consumer  
**Governing requirements:** PRD §8.4, PRD NFR-DAT-05, Roadmap §3 M4, M4 exit criteria 1–2  
**Governing invariants:** INV-003, INV-006, INV-009, INV-010, INV-014, INV-017  
**Governing ADRs:** ADR-009 (deterministic baseline authority), ADR-002 (Sourcing domain ownership)

---

## 1. Implementation Approach

### 1.1 Change map

| Area | Artifact | Change |
|---|---|---|
| Repo hygiene | `.gitignore` | Narrow negations so the generator/README/manifest under `data/synthetic/` are tracked while generated data stays ignored (FLAG-2) |
| Dataset generator | `data/synthetic/generator.py` (new) | Deterministic CLI generating five entity CSVs plus `manifest.json` |
| Dataset docs | `data/synthetic/README.md` (new) | Parameters, regeneration instructions, limitations |
| Dataset manifest | `data/synthetic/manifest.json` (generated, committed) | Parameters/hash, counts, anomaly labels, edge cases, per-use-case metrics |
| Source registry | `config/sourcing/sources.yaml` | Add one CSV source `synthetic_sourcing` authoritative for all five entities (FLAG-3) |
| Validation mappings | `config/sourcing/validation.yaml` | Add `synthetic_sourcing` sections mirroring the existing ERP field mappings |
| Unit tests | `tests/test_m4_dataset.py` (new) | Determinism, composition, labels, edge cases, manifest |
| Config tests | `tests/test_sourcing_validation_config.py` (extend) or `tests/test_m4_source_config.py` (new) | Synthetic source loads; coverage and enum behavior |
| Integration test | `tests/test_m4_ingestion.py` (new) | PostgreSQL-gated ingestion, provenance, idempotency, fallback queries |
| Assessment | `reports/docs/phases/m4/001-data-foundation/data_suitability_assessment.md` (new) | Per-use-case D-04 input + verdict |
| Evidence | `reports/docs/phases/m4/verification/001_data_foundation_verification.md` (new) | Commands, results, skips, residual risks |

No production code under `src/`, no migration, no route, permission, manifest-of-module, KPI, SLA, analytics, or report change is introduced.

### 1.2 Component responsibilities

| Component | Responsibility | Must not do |
|---|---|---|
| `generator.py` | Build deterministic business records, inject labels, write CSVs and manifest | Classify, compute baselines, touch the database or network, read wall-clock |
| `sources.yaml` / `validation.yaml` | Declare the synthetic CSV source and its field mappings | Add a new connector type or required field |
| Existing ingestion/worker | Parse, validate, normalize, promote synthetic rows | Learn any M4-specific behaviour |
| Manifest | Ground truth and reproducibility record | Be read by operational code |
| Assessment | Interpret dataset suitability for D-04 | Authorise ML or replace the D-04 decision |

### 1.3 Generator contract

- Invocation: `python data/synthetic/generator.py --output-dir data/synthetic/generated --manifest data/synthetic/manifest.json` with optional `--seed`, `--cutoff`, and `--verify-determinism`.
- Exit `0` on success; non-zero with a sanitized message on invalid parameters or partial output.
- The run is hermetic: no network, no database, no environment-dependent randomness, no current-time reads.
- Fixed defaults: seed `20261214`, cutoff `2026-11-30T23:59:00Z`, 18 months ending at the cutoff.
- Output files: `suppliers.csv`, `requisitions.csv`, `quotes.csv`, `purchase_orders.csv`, `deliveries.csv`, and the manifest.
- CSVs use UTF-8, comma delimiter, `\n` line endings, a header row, and rows sorted by `record_id`.
- Output is written atomically (temp files then rename); a failed run leaves no partial dataset presented as complete.

### 1.4 Source and validation configuration

Add one source to `sources.yaml`:

```yaml
  - source_id: synthetic_sourcing
    connector_type: csv
    authoritative_entities: [supplier, requisition, quote, purchase_order, delivery]
    external_id_field: record_id
    source_timestamp_field: source_timestamp
    options:
      encoding: utf-8
      delimiter: ","
      has_header: true
```

- The CSV connector binds one entity per fetch, so the same source serves five files submitted with `entity_types=[<entity>]`.
- All five CSVs carry uniform `record_id` and `source_timestamp` columns, which satisfies the source-level field settings without per-entity variation.
- `validation.yaml` gains a `synthetic_sourcing` block with one section per entity, mirroring the existing `erp_master_data` mappings and adding `quote_no → quote_number` and `delivery_no → delivery_number`. `record_id → external_record_id` and `source_timestamp → source_timestamp` are mapped in every section.
- The existing config validator requires validation sections for every authoritative entity; all five must be present or the module configuration is rejected.
- No new canonical field, normalization primitive, or rule is required: every target already exists from M2/M3.
- The source is used in isolation from `erp_master_data` (spec §9); loading both against one database would create duplicate curated rows per source.

### 1.5 CSV column contract

| File | Columns (in order) |
|---|---|
| `suppliers.csv` | `record_id, source_timestamp, data_origin, name, country, category` |
| `requisitions.csv` | `record_id, source_timestamp, data_origin, requisition_no, supplier_code, requested_on, needed_by, status` |
| `quotes.csv` | `record_id, source_timestamp, data_origin, quote_no, requisition_no, supplier_code, quoted_on, amount, currency, valid_until` |
| `purchase_orders.csv` | `record_id, source_timestamp, data_origin, po_number, requisition_no, supplier_code, ordered_on, committed_delivery_date, amount, currency, status` |
| `deliveries.csv` | `record_id, source_timestamp, data_origin, delivery_no, po_number, delivered_on, quantity, unit` |

- All supplier codes are `SYN-`-prefixed and all rows carry `data_origin=synthetic`; the durable synthetic marker is the `synthetic_sourcing` origin plus the prefix (NFR-DAT-05).
- Absent optional values are emitted as empty cells and normalize to `NULL`, never to a fabricated default.
- Money is emitted as exact decimal strings (`18,4` scale) with an ISO currency; no conversion.
- The quote `lead_time_days` attribute is deliberately **not** emitted (decision
  2026-12-16). The structural validator accepts only true integers for that
  target (SDD 004 §5 / M2-D05, `tests/test_sourcing_normalization.py`), and CSV
  cells are strings, so mapping it would quarantine every quote row. The three
  M4 use cases derive lead time from delivery committed-vs-delivered dates, so
  the quoted lead time is left `NULL` in curated synthetic rows. No production
  code, connector, or required-field change is introduced.

### 1.6 Manifest contract

`manifest.json` is canonical JSON (sorted keys, `\n`, UTF-8) with at least:

```json
{
  "schema_version": "1.0.0",
  "dataset_id": "synthetic-m4-reference",
  "parameters": { "seed": 20261214, "cutoff": "2026-11-30T23:59:00Z", "horizon_months": 18,
                  "supplier_count": 12, "category_distribution": {...},
                  "anomaly_rate": 0.08, "severity_mix": {...}, "currencies": {...} },
  "parameters_hash": "sha256:<hex>",
  "counts": { "supplier": 12, "requisition": 0, "quote": 0, "purchase_order": 0, "delivery": 0 },
  "use_cases": {
    "price_deviation":   { "eligible": 0, "anomalies": 0, "rate": 0.0, "severity": {...}, "missing_rate": 0.0, "variability": 0.0 },
    "lead_time":         { "...": "..." },
    "response_time":     { "...": "..." }
  },
  "anomalies": [ { "use_case": "lead_time", "entity": "delivery", "key": "SYN-DLV-0001",
                   "supplier_code": "SYN-SUP-01", "severity": "MEDIUM", "magnitude": "subtle",
                   "metric": "delay_days" } ],
  "edge_cases": { "thin_suppliers": [], "inactive_suppliers": [], "insufficient_data": [],
                  "missing_dates": [], "partial_deliveries": [], "cancelled_pos": [], "unlinked": [] }
}
```

- `parameters_hash` is SHA-256 over canonical JSON of `parameters`; any effective parameter change alters it.
- `anomalies` and `edge_cases` reference stable business keys, never internal database identifiers.
- `use_cases` carries the numbers the suitability assessment quotes, so the assessment and manifest cannot drift.

### 1.7 Generation logic (pseudocode)

```text
params = parse_args(); validate(params) or abort_before_writing()
rng = Random(params.seed)

suppliers = build_suppliers(params.category_distribution, params.currencies)
  # profiles: baseline price, lead days, response days, per-supplier variance
for month in 18 months ending at cutoff:
    for supplier in active_suppliers(month):
        create requisition(s) with requested_on/needed_by/status
        create quote(s) with quoted_on, amount, currency, lead_time_days
        create purchase_order(s) linked to requisition/quote
        create delivery(ies) with delivered_on, quantity, unit

apply_edge_cases(suppliers, chain, rng):
    thin suppliers (2), inactive supplier (1), missing dates (~3%),
    partial deliveries, one cancelled PO, unlinked records, insufficient-data case

for use_case in [price_deviation, lead_time, response_time]:
    eligible = eligible_records(use_case)
    n = round(len(eligible) * params.anomaly_rate)          # exact count
    picks = rng.sample(eligible, n)                          # disjoint per use case
    for record, i in picks:
        severity = weighted_choice(HIGH/MEDIUM/LOW = 20/50/30)
        magnitude = "strong" if i % 2 == 0 else "subtle"
        apply_deviation(record, use_case, magnitude)         # price uplift / delay days
        manifest.anomalies.append(label(record, use_case, severity, magnitude))

write_csvs(sorted_by_record_id); compute metrics(); write_manifest_atomically()
```

- Price deviation is applied to a PO whose linked quote is not itself a response-time anomaly, keeping labels disjoint.
- Lead-time deviation is applied to a delivery; response-time deviation to a quote.
- A record with a missing required input is never selected: it is ineligible, not normal.
- Strong deviations sit clearly outside normal variance; subtle deviations sit near the typical threshold so the baseline is not trivially perfect (FR-DF-12).

### 1.8 Metrics computation

For each use case the generator computes and records: eligible count, eligible count per supplier and category, missing-input rate, variability of the normal population (coefficient of variation), labelled anomaly count/rate, and severity/magnitude distribution. These are the same figures the assessment reports; no separate analytics code path is created.

### 1.9 Ingestion and determinism verification

- Determinism: run the generator twice with identical parameters into separate temp directories; assert byte-identical CSVs and manifests. Change one parameter; assert the hash and bytes change.
- Ingestion (PostgreSQL-gated): submit each CSV through `POST /api/v1/sourcing/ingestions/files` with `source_id=synthetic_sourcing` and the matching `entity_types`, in processing order; wait on the worker; assert `SUCCEEDED`.
- Assert curated counts match the manifest, every row carries `origin_source_id=synthetic_sourcing`, expected-valid rows raise no `ERROR` issues, and `SYN-` suppliers exist.
- Replay: re-submit one file with the same idempotency key; assert `200`/`created=false` and unchanged counts (INV-009).
- Query the thin supplier → category fallback and the `INSUFFICIENT_DATA` supplier/use case, confirming the D-02.1 inputs exist.

### 1.10 Assessment authoring

The assessment is written from the manifest and a short verification query set. It states the synthetic caveat, then per use case: data points, missing rate, variability/separability, anomaly rate, and a verdict. It cites the manifest hash so the evidence is pinned to one dataset version.

### 1.11 Failure behavior

| Failure | Behavior |
|---|---|
| Invalid parameters / inconsistent counts | Abort before writing; non-zero exit; sanitized message |
| Partial write or interrupted run | Temp files discarded; no manifest published |
| Generator output disagrees with manifest | Verification fails; dataset is not accepted |
| Synthetic source missing a validation section | Module configuration rejected by existing validator; health degraded; fix config before ingestion |
| Expected-valid row quarantines | Treated as a feature defect, not an accepted warning |
| Duplicate submission replay | `created=false`; no duplicate curated effects |

### 1.12 Test strategy

| Test file | Coverage | Database |
|---|---|---|
| `tests/test_m4_dataset.py` | CLI success/failure, byte determinism, parameter-hash sensitivity, counts, 18-month horizon, 12 suppliers/3 categories, ~8% per use case, severity 20/50/30, strong/subtle, edge cases, manifest schema | No |
| `tests/test_m4_source_config.py` | `synthetic_sourcing` loads; five authoritative entities each have a validation section; field mappings and enum behavior; existing sources unchanged | No |
| `tests/test_m4_ingestion.py` | Five uploads, curated counts, provenance, no `ERROR` for expected-valid rows, idempotent replay, fallback and `INSUFFICIENT_DATA` queries | Yes (`BOPF_TEST_DATABASE_URL`) |

No new dependency is added; the generator uses the standard library, and tests reuse existing submission/worker helpers.

### 1.13 Verification and rollback

- Gates: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, `uv run pytest`; PostgreSQL tests with `BOPF_TEST_DATABASE_URL` or recorded skips.
- Confirm existing config/module tests still pass after adding the source (source counts or exact key assertions may need updating, without weakening intent).
- Record evidence in `reports/docs/phases/m4/verification/001_data_foundation_verification.md`.
- **Rollback:** delete the generated outputs and manifest, remove the `synthetic_sourcing` block from `sources.yaml` and `validation.yaml`, and revert the `.gitignore` negations. No schema or data migration exists to reverse.

### 1.14 Handoff

- **SDD 002** consumes the curated synthetic rows and the fallback / `INSUFFICIENT_DATA` cases; it owns all baseline logic.
- **SDD 003** consumes anomaly signal references; it owns persistence.
- **SDD 004** consumes the manifest as the labelled evaluation set; it is gated by D-04.
- **D-04** consumes `data_suitability_assessment.md` as its approval artifact.

---

## 2. Resolved Plan Questions

| Question | Decision |
|---|---|
| Where does the generator live? | `data/synthetic/generator.py`, tracked via the FLAG-2 negations |
| One source or five? | One CSV source, `synthetic_sourcing`, authoritative for all five entities |
| How does one source serve five entity shapes? | Uniform `record_id` / `source_timestamp` columns plus per-entity validation mappings |
| Is a quote number required? | Emit `quote_no` and map it to `quote_number` for stable keys; unique by construction |
| Is the manifest committed? | Yes; generated CSVs are ignored |
| Where is generated output written? | `data/synthetic/generated/` (ignored) |
| What cutoff? | `2026-11-30T23:59:00Z`, so history ends before the current date |
| Are metrics in the manifest? | Yes; the assessment quotes them directly |
| Does this feature add code under `src/`? | No; config, generator, tests, docs only |

---

## 3. Implementation Constraints

1. No migration, ORM, route, permission, module-manifest, KPI, SLA, analytics, or report change.
2. No new connector type, normalization primitive, or canonical field.
3. No new runtime dependency; generator and tests use the standard library plus existing tooling.
4. No wall-clock, network, or database access in generation.
5. No fabricated default for a missing value; missing stays `NULL`/unmeasurable.
6. No currency conversion or unit inference.
7. Synthetic data is never loaded alongside `erp_master_data` for the M4 evaluation database.
8. Anomaly labels never enter operational tables or drive operational state.
9. No DVC, MLflow, or experiment-tracking artifact (D-06 governs that separately).
10. Generated CSVs are never committed; only generator, README, and manifest are tracked.

---

## 4. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| New source config rejected because a validation section is missing | Config test asserts all five sections; add both files in one change |
| Cross-source duplicate curated rows | Source isolation constraint; ingestion test uses a clean database |
| Randomness drifts across Python versions | Pin via `uv.lock`; document "same interpreter and parameters"; hash parameters, not bytes |
| Anomalies too easy or too hard to detect | Strong/subtle split; D-02 baseline decides; assessment records separability |
| Dataset too large for upload limits | ~2k rows is far below the 100k CSV cap; verified by manifest counts |
| Assessment drifts from data | Metrics generated into the manifest; assessment cites the manifest hash |

---

## 5. Impact on Existing Systems

- `sources.yaml` gains one source; the module health `sources` count changes, and any exact-count assertion must be updated.
- `validation.yaml` gains one source block; coverage validation now also checks five synthetic entity sections.
- No existing source, mapping, required field, rule, or version changes.
- No M1–M3 runtime behaviour changes.

---

## 6. Approval

**Feature spec:** Approved — 2026-12-14 by the project owner.  
**Feature plan:** Approved — 2026-12-14 by the project owner.  
**Feature tasks:** Approved — 2026-12-14 by the project owner; see [`tasks.md`](tasks.md).  
**Implementation authorization:** Not granted — awaiting explicit execution authorization.
