# Stage 1 Verification — Synthetic Data Foundation & Suitability Assessment (`001`)

**Date:** 2026-12-16
**Scope:** M4 Stage 1 (`001-data-foundation`), config-only source/validation addition, deterministic generator, manifest, ingestion evidence, suitability assessment.
**Dataset pin:** `parameters_hash = sha256:8fe19f9483bc101b45066011756619c0ab8c2cca1c44e05ccbb980b45174ef50`, seed `20261214`, cutoff `2026-11-30T23:59:00Z`.

## Evidence summary

| Check | Command | Result |
|---|---|---|
| Lock integrity | `uv lock --check` | Resolved 139 packages, no changes |
| Format | `uv run ruff format --check .` | 426 files already formatted |
| Lint | `uv run ruff check .` | All checks passed |
| Types | `uv run mypy .` | Success, no issues in 285 source files (strict) |
| Determinism | `uv run python data/synthetic/generator.py --verify-determinism` | Byte-identical CSVs + manifest; changed seed changes the hash |
| Full suite | `uv run pytest -q` (disposable `bopf_test`, PostgreSQL 16) | **1166 passed, 1 deselected, 0 failed**, 93.78% coverage, 239.35 s |

The `1 deselected` test is the pre-existing `qualification` marker, unchanged from the
Stage 0 baseline (1137 passed). The increase reflects the new M4 unit, config, and
ingestion tests.

## Determinism and manifest

- Two runs with identical parameters produced byte-identical CSV files and manifest.
- Changing the seed changed `parameters_hash` and the bytes.
- The committed `data/synthetic/manifest.json` equals a fresh in-process build
  (`test_committed_manifest_matches_generator_output`).
- Actual counts: supplier 12, requisition 430, quote 582, purchase order 430,
  delivery 448; all within the declared bands.
- Anomaly rates per use case: price 7.29%, lead time 7.98%, response 8.08% —
  all within 5–10%; severity ≈ 20/50/30; both strong and subtle magnitudes present.

## Ingestion evidence (`tests/test_m4_ingestion.py`, PostgreSQL-gated)

Five `synthetic_sourcing` CSVs were uploaded through the real file-submission
boundary and executed by the worker, in relationship order:

- Every run returned `SUCCEEDED`; `received == valid == manifest count`,
  `quarantined == 0`, and no `ERROR`-severity issue for any entity.
- Curated counts in `sourcing.suppliers/requisitions/quotes/purchase_orders/deliveries`
  equal the manifest counts; every derived row has `origin_source_id=synthetic_sourcing`.
- Provenance is preserved: `first_ingestion_run_id` matches the upload run.
- Replay with a new idempotency key did not duplicate suppliers; `first_ingestion_run_id`
  was preserved and `last_ingestion_run_id` advanced (INV-009).
- Fallback inputs exist: every supplier has a category; thin suppliers
  `SYN-SUP-09`/`SYN-SUP-12` have < 20 deliveries; `SYN-SUP-08` has zero quotes
  (`INSUFFICIENT_DATA` for price and response).
- Missing committed/actual dates survived as `NULL` in curated rows, not fabricated.

## Acceptance criteria

| AC | Status | Evidence |
|---|---|---|
| AC-01 hermetic generation | Met | CLI/tests; no wall-clock/network/DB; fixed seed/cutoff |
| AC-02 18 months, 12 suppliers, 3 categories | Met | `test_horizon_is_eighteen_consecutive_months`, `test_twelve_suppliers_across_three_categories` |
| AC-03 five entities, attributes, bands | Met (see deviation) | `test_counts_within_declared_bands`; ingestion counts; quote `lead_time_days` deviation below |
| AC-04 synthetic marker/prefix/origin | Met | `test_every_supplier_is_visibly_synthetic`, `test_csv_rows_match_manifest_counts_and_origin`, curated provenance |
| AC-05 ~8% independent, 20/50/30, strong/subtle | Met | `test_anomaly_rate_*`, `test_severity_mix_*`, `test_both_magnitude_classes_present`, `test_use_case_labels_are_independent` |
| AC-06 manifest labels + edge cases | Met | `test_labels_are_stable_and_complete`, `test_documented_edge_cases_present` |
| AC-07 thin fallback + INSUFFICIENT_DATA | Met | manifest + ingestion SQL assertions |
| AC-08 bounded quality cases | Met | `test_missing_dates_stay_blank_not_fabricated`, manifest edge cases, ingestion NULL checks |
| AC-09 ingest, no ERROR, replay-safe | Met | `tests/test_m4_ingestion.py` |
| AC-10 byte determinism + hash sensitivity | Met | `test_determinism_and_hash_sensitivity`, CLI `--verify-determinism` |
| AC-11 assessment, four questions, verdicts | Met | `data_suitability_assessment.md` |
| AC-12 only generator/README/manifest/assessment/evidence tracked | Met | `git status`; `git check-ignore` confirms generated CSVs ignored |
| AC-13 no schema/route/permission/KPI/SLA/analytics/report/module-manifest change | Met | diff touches only `config/sourcing/*`, `data/synthetic/*`, `tests/*`, and the `001` docs |
| AC-14 lint/format/type/test pass | Met | table above |

## Documented deviation

`quote.lead_time_days` is **not** in the synthetic CSV mapping (decision 2026-12-16,
`plan.md` §1.5, `spec.md` §4.1). The structural validator intentionally accepts only
true integers for that target (`tests/test_sourcing_normalization.py:385`), and CSV
cells are strings, so mapping it would quarantine every quote row. The three M4 use
cases derive lead time from delivery committed-vs-delivered dates, so the quoted lead
time is `NULL` in curated synthetic rows. No production code, connector, or
required-field change was made; the generator remains standard-library only.

## Limitations and residual risks

- The dataset is synthetic; suitability verdicts are conditional on that (see the
  assessment's synthetic caveat and cross-cutting limitations).
- D-04 remains open; this stage does not approve ML.
- `legacy_requisitions` and `erp_master_data` remain configured; `synthetic_sourcing`
  must continue to be loaded in isolation (FLAG-3).
- No commit or push was performed; that requires explicit, operation-scoped
  authorization.
