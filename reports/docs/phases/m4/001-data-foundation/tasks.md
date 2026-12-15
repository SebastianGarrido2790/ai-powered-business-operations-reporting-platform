# 001 — Historical Synthetic Dataset & Data Suitability Assessment: Tasks

**Status:** Approved — feature tasks approved by the project owner 2026-12-14; implementation not yet authorized  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-14) · [`plan.md`](plan.md)  
**Phase stage:** Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D01; D-02/D-02.1 as downstream consumer

---

## Prerequisites and Ordering

- Spec approved 2026-12-14 with FLAG-1–4 resolved.
- Plan approved; explicit execution authorization issued before any implementation task starts.
- Phase 0 (repo enablement) precedes Phase 1.
- Phase 1 (config) precedes Phases 2–3; Phase 2 precedes 3; Phases 2–3 precede 4; Phase 5 follows all.
- PostgreSQL-gated tasks may be skipped only with the reason recorded.

Dependency spine: `0.1 → 1.x → 2.1 → 2.2 → (2.3, 2.4) → 2.5 → 2.6 → (2.7, 2.8, 2.9) → 3.x → 4.x → 5.x`.

---

## Phase 0 — Repository Enablement

### Task 0.1 — Track synthetic generator metadata
- **Objective:** Make the generator, README, and manifest trackable while generated CSVs stay ignored.
- **Covers:** FLAG-2; AC-12.
- **Scope:** Change `data/` to `data/*` in `.gitignore`; add negations for `data/synthetic/`, `generator.py`, `README.md`, `manifest.json`; leave `data/` contents otherwise ignored.
- **Files:** `.gitignore`.
- **Depends on:** none.
- **Done when:** `git check-ignore -v` reports the three metadata paths as trackable and a sample `data/synthetic/generated/suppliers.csv` as ignored.
- **Validation:** Run `git check-ignore` for both cases; inspect `git status` shows no generated files.

---

## Phase 1 — Source and Validation Configuration

### Task 1.1 — Add the synthetic CSV source
- **Objective:** Register `synthetic_sourcing` as a CSV source authoritative for all five entities.
- **Covers:** FR-DF-19, FR-DF-20; AC-09, AC-13.
- **Scope:** Append the source from plan §1.4 to `sources.yaml`; do not alter existing sources.
- **Files:** `config/sourcing/sources.yaml`.
- **Depends on:** 0.1.
- **Done when:** The sources file parses and the source exposes `supplier, requisition, quote, purchase_order, delivery`, `external_id_field=record_id`, `source_timestamp_field=source_timestamp`.
- **Validation:** Load the registry in a scratch Python run or a focused test.

### Task 1.2 — Add synthetic validation mappings
- **Objective:** Map every synthetic CSV field to existing canonical targets.
- **Covers:** FR-DF-04, FR-DF-18; AC-03, AC-09.
- **Scope:** Add a `synthetic_sourcing` block with five entity sections mirroring `erp_master_data`, plus `quote_no → quote_number`, `delivery_no → delivery_number`, `record_id → external_record_id`, `source_timestamp → source_timestamp`; reuse existing date/decimal/enum declarations.
- **Files:** `config/sourcing/validation.yaml`.
- **Depends on:** 1.1.
- **Done when:** Validation configuration loads with all five authoritative entities covered and no new canonical field or rule.
- **Validation:** Existing config coverage check plus a focused load test.

### Task 1.3 — Test the synthetic source configuration
- **Objective:** Prove the new source loads, maps correctly, and does not disturb existing sources.
- **Covers:** AC-09, AC-13.
- **Scope:** Assert all five validation sections exist; assert unknown enum quarantines; assert existing source sections are unchanged.
- **Files:** `tests/test_m4_source_config.py` (new) or extend `tests/test_sourcing_validation_config.py`.
- **Depends on:** 1.2.
- **Done when:** The test passes; a deliberately missing entity section fails.
- **Validation:** `uv run pytest tests/test_m4_source_config.py`.

### Task 1.4 — Reconcile existing config/module tests
- **Objective:** Update any exact source-count or health expectation broken by one new source.
- **Covers:** AC-13.
- **Scope:** Update assertions only; do not weaken intent.
- **Files:** Existing config/module test files identified by a failing run.
- **Depends on:** 1.3.
- **Done when:** The full non-DB suite passes.
- **Validation:** `uv run pytest`.

---

## Phase 2 — Dataset Generator

### Task 2.1 — Generator skeleton and parameters
- **Objective:** Create the CLI, typed parameters, validation, and fail-fast behavior.
- **Covers:** FR-DF-01, FR-DF-02; AC-01, AC-02.
- **Scope:** Parse `--output-dir`, `--manifest`, `--seed`, `--cutoff`, `--verify-determinism`; validate counts/rates; abort before writing.
- **Files:** `data/synthetic/generator.py`.
- **Depends on:** 1.4.
- **Done when:** Invalid parameters exit non-zero with a sanitized message and write nothing.
- **Validation:** CLI smoke tests for valid and invalid parameters.

### Task 2.2 — Supplier and requisition chain
- **Objective:** Generate 12 suppliers across 3 categories and their monthly requisitions.
- **Covers:** FR-DF-03, FR-DF-04, FR-DF-05; AC-02, AC-03.
- **Scope:** Deterministic supplier profiles; requisition dates/status; category distribution 5/4/3; supplier/category baselines for later anomalies.
- **Files:** `data/synthetic/generator.py`.
- **Depends on:** 2.1.
- **Done when:** Supplier count, category mix, and requisition count meet the declared bands for a fixed seed.
- **Validation:** Unit assertions in `tests/test_m4_dataset.py`.

### Task 2.3 — Quotes, purchase orders, and deliveries
- **Objective:** Complete the entity chain with currencies and relationships.
- **Covers:** FR-DF-04, FR-DF-05, FR-DF-06; AC-03.
- **Scope:** Quotes with amounts/currencies/lead times; POs with committed dates/status; deliveries with quantities/units; USD-dominant/EUR-minority mix; no conversion.
- **Files:** `data/synthetic/generator.py`.
- **Depends on:** 2.2.
- **Done when:** Every PO links to a supplier and requisition; every delivery links to a PO; counts land in the plan bands.
- **Validation:** Unit assertions on relationship integrity and currency mix.

### Task 2.4 — Bounded quality edge cases
- **Objective:** Add the edge cases required by the spec.
- **Covers:** FR-DF-15, FR-DF-16, FR-DF-17, FR-DF-18; AC-07, AC-08.
- **Scope:** Two thin suppliers, one inactive supplier, one insufficient-data supplier/use case, missing dates (~3%), partial deliveries, one cancelled PO, documented unlinked records.
- **Files:** `data/synthetic/generator.py`.
- **Depends on:** 2.3.
- **Done when:** Every edge case is reachable in the curated data and recorded in the manifest.
- **Validation:** Unit assertions on each edge case and its manifest entry.

### Task 2.5 — Anomaly injection and labels
- **Objective:** Inject independent, labelled anomalies per use case.
- **Covers:** FR-DF-10, FR-DF-11, FR-DF-12, FR-DF-13, FR-DF-14; AC-05, AC-06.
- **Scope:** Exact `round(eligible × 0.08)` per use case; disjoint label sets; severity 20/50/30; strong/subtle magnitudes; labels only in the manifest.
- **Files:** `data/synthetic/generator.py`.
- **Depends on:** 2.4.
- **Done when:** Per-use-case rate is within rounding tolerance of 8%, labels are disjoint, and no label appears in a CSV.
- **Validation:** Unit assertions on rates, disjointness, severity/magnitude, and absence from CSVs.

### Task 2.6 — Deterministic writers and manifest
- **Objective:** Write byte-stable CSVs and a canonical manifest with metrics and hash.
- **Covers:** FR-DF-07, FR-DF-09, FR-DF-13, FR-DF-23; AC-01, AC-04, AC-10.
- **Scope:** Uniform columns, sorted rows, UTF-8/`\n`, exact decimals, atomic writes, canonical JSON manifest, parameter hash, per-use-case metrics.
- **Files:** `data/synthetic/generator.py`; `data/synthetic/manifest.json` (generated).
- **Depends on:** 2.5.
- **Done when:** Two identical runs are byte-identical; a parameter change alters the hash.
- **Validation:** Determinism test comparing two temp output directories.

### Task 2.7 — Dataset README
- **Objective:** Document parameters, regeneration, and limitations.
- **Covers:** FR-DF-09, FR-DF-25; AC-11 (supporting).
- **Scope:** Commands, fixed seed/cutoff, composition, anomaly design, synthetic marking, limitations and realism gaps.
- **Files:** `data/synthetic/README.md`.
- **Depends on:** 2.6.
- **Done when:** A reader can regenerate the dataset and understand its limits without reading code.
- **Validation:** Review against plan §1.3–§1.5.

### Task 2.8 — Generator unit tests
- **Objective:** Lock composition, labels, edge cases, and manifest behavior.
- **Covers:** AC-01–AC-08, AC-10.
- **Scope:** Tests from plan §1.12 for `test_m4_dataset.py`.
- **Files:** `tests/test_m4_dataset.py`.
- **Depends on:** 2.6, 2.7.
- **Done when:** Tests pass and cover each acceptance criterion they own.
- **Validation:** `uv run pytest tests/test_m4_dataset.py`.

### Task 2.9 — Commit the generated manifest
- **Objective:** Produce and track the manifest for the default parameters.
- **Covers:** AC-06, AC-12.
- **Scope:** Run the generator with defaults; commit only `manifest.json` and the metadata files.
- **Files:** `data/synthetic/manifest.json`.
- **Depends on:** 2.8.
- **Done when:** Manifest is tracked; generated CSVs are ignored; `git status` is clean apart from intended files.
- **Validation:** `git check-ignore` and `git status`.

---

## Phase 3 — Ingestion and End-to-End Verification

### Task 3.1 — Ingestion harness
- **Objective:** Submit the five generated CSVs through the real file endpoint and await the worker.
- **Covers:** FR-DF-19, FR-DF-21; AC-09.
- **Scope:** Upload in processing order with `source_id=synthetic_sourcing` and per-file `entity_types`; reuse existing helpers; no sleep-based waits.
- **Files:** `tests/test_m4_ingestion.py`.
- **Depends on:** 2.9.
- **Done when:** All five runs return `201` and complete `SUCCEEDED`.
- **Validation:** PostgreSQL-gated test run.

### Task 3.2 — Curated counts and provenance
- **Objective:** Prove the data lands correctly and is visibly synthetic.
- **Covers:** FR-DF-08, FR-DF-19; AC-04, AC-09.
- **Scope:** Compare curated counts to the manifest; assert `origin_source_id=synthetic_sourcing`, `SYN-` codes, and no `ERROR` issues for expected-valid rows.
- **Files:** `tests/test_m4_ingestion.py`.
- **Depends on:** 3.1.
- **Done when:** Counts and provenance match exactly; expected warnings are documented.
- **Validation:** PostgreSQL-gated assertions.

### Task 3.3 — Idempotent replay
- **Objective:** Prove re-submission creates no duplicate effects.
- **Covers:** FR-DF-21; AC-09.
- **Scope:** Re-submit one file with the same idempotency key; assert `200`/`created=false` and unchanged counts.
- **Files:** `tests/test_m4_ingestion.py`.
- **Depends on:** 3.2.
- **Done when:** Counts are unchanged after replay.
- **Validation:** PostgreSQL-gated assertion.

### Task 3.4 — Fallback and insufficient-data evidence
- **Objective:** Confirm the dataset actually exercises D-02.1 inputs.
- **Covers:** FR-DF-15, FR-DF-16; AC-07.
- **Scope:** Query thin-supplier history and the no-eligible-record case; assert the data needed for category fallback and `INSUFFICIENT_DATA` exists.
- **Files:** `tests/test_m4_ingestion.py`.
- **Depends on:** 3.2.
- **Done when:** Both cases are demonstrated from curated rows.
- **Validation:** PostgreSQL-gated assertions.

---

## Phase 4 — Data Suitability Assessment

### Task 4.1 — Extract assessment metrics
- **Objective:** Read the per-use-case metrics from the manifest and cross-check against curated counts.
- **Covers:** FR-DF-23; AC-11.
- **Scope:** Tabulate data points, missing rate, variability/separability, and anomaly rate per use case.
- **Files:** `reports/docs/phases/m4/001-data-foundation/data_suitability_assessment.md` (draft).
- **Depends on:** 3.4.
- **Done when:** Every number in the assessment traces to the manifest or a recorded query.
- **Validation:** Manual cross-check against the manifest.

### Task 4.2 — Author the assessment and verdicts
- **Objective:** Answer the four D-04 questions per use case and state verdicts.
- **Covers:** FR-DF-22, FR-DF-24, FR-DF-25; AC-11.
- **Scope:** One section per use case, findings versus the 5–10% anomaly expectation, explicit `PROCEED`/`PROCEED_FOR_SUBSET`/`DO_NOT_PROCEED`, synthetic caveat, limitations, manifest hash.
- **Files:** `reports/docs/phases/m4/001-data-foundation/data_suitability_assessment.md`.
- **Depends on:** 4.1.
- **Done when:** The report is complete and internally consistent; it states that it does not authorise ML.
- **Validation:** Review against spec §5 and D-04's four questions.

---

## Phase 5 — Verification and Scope Check

### Task 5.1 — Static quality gates
- **Objective:** Run formatting, lint, and type checks.
- **Covers:** AC-14.
- **Scope:** `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`.
- **Depends on:** 4.2.
- **Done when:** All pass with no suppressions added.
- **Validation:** Recorded command output.

### Task 5.2 — Test suite
- **Objective:** Run the unit and PostgreSQL-gated suites.
- **Covers:** AC-14, AC-09.
- **Scope:** `uv run pytest`; optionally with `BOPF_TEST_DATABASE_URL`.
- **Depends on:** 5.1.
- **Done when:** Green, or skips explicitly explained.
- **Validation:** Recorded results.

### Task 5.3 — Scope and regression check
- **Objective:** Prove no unintended change.
- **Covers:** AC-12, AC-13.
- **Scope:** Diff review: no `src/` change, no migration, no route/permission/manifest change; only the two config files, generator, tests, docs, `.gitignore`.
- **Depends on:** 5.2.
- **Done when:** The diff matches the plan's change map.
- **Validation:** `git diff --stat` review.

### Task 5.4 — Verification evidence record
- **Objective:** Record evidence and residual risks.
- **Covers:** AC-14; DoD item 4.
- **Scope:** Commands, results, skips, determinism proof, ingestion counts, assessment reference.
- **Files:** `reports/docs/phases/m4/verification/001_data_foundation_verification.md`.
- **Depends on:** 5.3.
- **Done when:** The record is complete and links the manifest hash and assessment.
- **Validation:** Review against spec §11 DoD.

---

## Acceptance Traceability

| Spec criterion | Tasks |
|---|---|
| AC-01 deterministic generator | 2.1, 2.6, 2.8 |
| AC-02 horizon/supplier/category | 2.2, 2.8 |
| AC-03 five entities and volumes | 1.2, 2.2, 2.3, 2.8 |
| AC-04 synthetic marking | 2.6, 3.2 |
| AC-05 anomaly rates/mix | 2.5, 2.8 |
| AC-06 manifest labels | 2.5, 2.6, 2.9 |
| AC-07 fallback/insufficient | 2.4, 3.4 |
| AC-08 quality edge cases | 2.4, 2.8 |
| AC-09 ingestion/idempotency | 1.1–1.3, 3.1–3.3 |
| AC-10 byte-identical regeneration | 2.6, 2.8 |
| AC-11 suitability assessment | 4.1, 4.2 |
| AC-12 tracked vs ignored | 0.1, 2.9, 5.3 |
| AC-13 no unrelated changes | 1.4, 5.3 |
| AC-14 quality gates | 5.1, 5.2 |

---

## Completion Evidence Checklist

- [ ] Determinism proven by two byte-identical runs and a hash change on parameter change.
- [ ] Composition, anomaly rates, severity/magnitude, and every edge case asserted.
- [ ] Manifest committed; generated CSVs ignored.
- [ ] Five-file ingestion succeeds with matching curated counts and provenance.
- [ ] Replay is idempotent; no duplicate curated effects.
- [ ] Thin-supplier fallback and `INSUFFICIENT_DATA` inputs demonstrated.
- [ ] Assessment complete with per-use-case verdicts and manifest hash.
- [ ] Ruff, Mypy, and Pytest recorded; DB skips explicit.
- [ ] Diff matches the change map; no `src/`, migration, route, or permission change.

---

## Approval

**Tasks:** Approved — 2026-12-14 by the project owner.  
**Plan:** Approved — 2026-12-14 by the project owner.  
**Spec:** Approved — 2026-12-14.  
**Implementation authorization:** Not granted — awaiting explicit execution authorization.
