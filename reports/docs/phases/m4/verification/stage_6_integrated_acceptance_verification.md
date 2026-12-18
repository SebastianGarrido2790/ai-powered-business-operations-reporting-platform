# Stage 6 Integrated Acceptance and One-Time Falsification Verification Evidence

**Date:** 2026-12-18
**Status:** **Passed (2026-12-18)**
**Governing artifact:** [`execution_plan.md`](../../execution_plan.md), Stage 6

## 1. Environment

- PostgreSQL 16 on the local Docker environment
- Disposable database: `bopf_stage6`
- Test URL: `postgresql+psycopg://postgres:postgres@127.0.0.1:5433/bopf_stage6`
- Detection period: `2026-11-01`
- Synthetic source: `synthetic_sourcing`
- M4 seed: `20261214`
- M4 cutoff: `2026-11-30T23:59:00Z`

## 2. Integrated Acceptance Matrix

| Area | Evidence | Result |
|---|---|---|
| Synthetic data | Generator manifest and five CSV inputs ingested through real file submission and worker execution | Pass |
| Manifest parity | Every manifest entity count and every labelled anomaly business key aligned to the synthetic curated snapshot | Pass |
| Deterministic detection | Detection job submitted through the API and executed only in the worker | Pass |
| Persisted reconciliation | 63 persisted signals matched independent `002` engine recomputation | Pass |
| Persisted API reconciliation | 63 API rows matched the independent recomputation and persisted values | Pass |
| BI view reconciliation | 63 `analytics_sourcing.v_anomaly_signals` rows matched the independent recomputation | Pass |
| Replay and idempotency | Repeated submission returned the existing job; replay produced no duplicate or rewritten snapshot | Pass |
| API filters and pagination | Period, use case, and classification filters passed; ordered pages and a bounded 10-row lead-time page passed | Pass |
| BI role isolation | `bopf_bi_reader` could read the anomaly view and could not read `sourcing.anomaly_signals` | Pass |
| Conditional ML evidence | Activated tracking state matched Stage 4 and Stage 5 evidence | Pass |
| One-time falsification | Exactly one persisted classification discrepancy was detected, then restored | Pass |

## 3. Clean Run Measurements

The clean detection run produced:

- Persisted and reconciled signals: 63
- `ANOMALY`: 5
- `NORMAL`: 58
- `INSUFFICIENT_DATA`: 0
- Severity `HIGH`: 1
- Severity `MEDIUM`: 1
- Severity `LOW`: 3
- Severity `NONE`: 58

The reconciled signals covered:

- `lead_time`: 20
- `price_deviation`: 11
- `response_time`: 32

Baseline false negatives are not pipeline failures. The manifest labels were checked for
presence and synthetic provenance. Eligibility, classification, and false negatives were
determined independently from the curated snapshot and the `002` engine.

## 4. API and View Checks

The acceptance test fetched the API in pages using period filters and the `limit` and
`offset` parameters. It verified:

- API keys exactly matched persisted keys
- Classification, severity, deviation, baseline, baseline basis, method, version,
  origin source, evidence window, and observed metric matched the independent oracle
- Ordering followed the API contract
- Use case and classification filters returned only matching rows
- The anomaly view contained the same key set and reconciled fields

## 5. Conditional ML Evidence

Stage 4 and Stage 5 are activated by three approved result envelopes.

- D-04 result: all three use cases remain deterministic with
  `DOES_NOT_CLEAR_THRESHOLD`
- Tracked MLflow run:
  `384f6c70160044c6af6cc68be2a6fbf1`
- Tracking store: local Git ignored `mlruns/`
- No model binary or model registry entry exists
- DVC remains deferred
- No runtime ML dependency or operational ML integration exists

Evidence: [`004_ml_evaluation_verification.md`](004_ml_evaluation_verification.md),
[`005_ml_reproducibility_verification.md`](005_ml_reproducibility_verification.md),
[`tracking_record.md`](../005-ml-reproducibility/tracking_record.md).

## 6. One-Time Falsification

The test first completed a clean run and reconciliation. It then changed exactly one
persisted signal after the clean run:

```sql
UPDATE sourcing.anomaly_signals
SET classification = 'ANOMALY'
WHERE use_case = 'lead_time'
  AND entity_type = 'delivery'
  AND entity_id = '16b1b85f-f91f-4e55-9b4e-edac06f37865'
  AND detection_period = '2026-11-01'
  AND detection_method = 'deterministic'
  AND classification = 'NORMAL';
```

Before:

```text
lead_time | delivery | 16b1b85f-f91f-4e55-9b4e-edac06f37865 | NORMAL | NONE
```

After:

```text
lead_time | delivery | 16b1b85f-f91f-4e55-9b4e-edac06f37865 | ANOMALY | NONE
```

Exact failing assertion:

```text
assert len(falsification) == 1
```

The reconciliation returned exactly one localized discrepancy:

```text
signal ('lead_time', 'delivery', '16b1b85f-f91f-4e55-9b4e-edac06f37865',
'2026-11-01', 'deterministic') field classification:
expected 'NORMAL', got 'ANOMALY'
```

No other key or field discrepancy was reported.

Restore SQL:

```sql
UPDATE sourcing.anomaly_signals
SET classification = 'NORMAL'
WHERE use_case = 'lead_time'
  AND entity_type = 'delivery'
  AND entity_id = '16b1b85f-f91f-4e55-9b4e-edac06f37865'
  AND detection_period = '2026-11-01'
  AND detection_method = 'deterministic';
```

The clean reconciliation was rerun after restore and passed with zero discrepancies.

## 7. Phase Exit Criteria

| Exit criterion | Evidence | Status |
|---|---|---|
| 1. Deterministic anomaly baselines implemented and tested | Stage 2 and Stage 6 reconciliation evidence | Pass |
| 2. Historical data suitability assessed and documented per use case | Stage 1 data suitability assessment and synthetic manifest | Pass |
| 3. Candidate ML models evaluated against baselines where justified | Stage 4 report and all three activated use-case outcomes | Pass |
| 4. Model performance and limitations documented | Stage 4 report and Stage 5 tracking record | Pass |
| 5. Only demonstrated measurable improvement is considered for integration | No use case cleared the threshold; no model integration exists | Pass |
| 6. Non-clearing use cases remain deterministic | Stage 4 verdicts and operational deterministic signal path | Pass |

## 8. Quality and Regression Evidence

Executable evidence for this stage:

- `tests/test_m4_ingestion.py::test_m4_integrated_acceptance_and_one_time_falsification`
- Focused result on `bopf_stage6`: 1 passed
- M4 ingestion file: 2 passed on `bopf_stage6`
- Ruff format: `479 files already formatted`
- Ruff lint: `All checks passed`
- Mypy: `Success: no issues found in 317 source files`
- Full suite on `bopf_test`: `1720 passed, 1 deselected, 59 warnings`
- Coverage: `94.24%` against a `70%` required floor

## 9. Residual Risks and Limitations

- Synthetic data is not a substitute for production effectiveness evidence.
- The acceptance oracle uses the implemented `002` engine and extraction boundary, so
  a shared implementation defect may not be independently discovered. The stored row,
  API, and view are still independently reconciled against the recomputed values.
- Label alignment proves business key presence and synthetic provenance; it does not
  require deterministic baseline false negatives to disappear.
- The controlled mutation is intentionally local and disposable. The production database
  was not modified.
