# M3 Stage 7 Verification: Integrated Acceptance & Synthetic BI Dataset

**SDD:** `007-integrated-acceptance`
**Date:** 2026-12-12
**Status:** Passed. Executable evidence complete and passing; M3 exit criterion 6 owner sign-off confirmed by the project owner on 2026-12-12 (see below).
**Database:** PostgreSQL (Docker, local `bopf_test` on `127.0.0.1:5433`); Alembic head applied by the `sourcing_engine` fixture.

## Delivered

- `tests/support/m3_dataset.py` — deterministic inventory (fixed literals, no `random`, no wall-clock): fixed cutoff `2026-06-30T23:59:00Z`, six months Jan–Jun 2026 plus CUMULATIVE, six supplier identities (`SYN-AAA/BBB/CCC/DDD/PAIR` ERP + `SYN-PAIR` supplier-file pair), USD+EUR, every record `data_origin="synthetic"`. Emitters: ERP-stub payloads via a `MockTransport` reusing `tests/support/erp_stub.py` routes/token, supplier CSV bytes for `supplier_file`, and a deterministic quotes XLSX workbook (proven by round-trip parse; not ingested in the E2E run because a second quote source-qualified stream would create separate curated quote rows and pollute the oracle — the XLSX emitter itself is covered by `test_m3_dataset.py`).
- `tests/support/m3_ground_truth.py` — hand-derived oracle (no imports from `app.modules.sourcing.analytics` or any SDD 002 KPI code; enforced by an AST import test). Rates stored as numerator/denominator plus exact ratio; SLA expectations derived from the active `config/sourcing/slas.yaml`.
- `tests/test_m3_acceptance_e2e.py` — DB-gated E2E/failure/falsification suite (14 tests) through real submission, worker, refresh, views, reports, validation, and API boundaries.
- `tests/test_m3_dataset.py`, `tests/test_m3_ground_truth.py` — non-DB self-checks (coverage matrix, byte-identical rebuilds, import-freedom, exact fraction reduction).

### Defect found and fixed during Stage 7

`config/sourcing/validation.yaml` declared no `requisition_no` field for `purchase_order`, although the canonical field list, promotion, and link resolution all support `purchase_orders.requisition_number`. Through real ingestion the field was dropped, so `QUOTE_TO_PO_PRICE_VARIANCE` could never be non-null. Fixed by adding the missing field declaration (upper-case identifier, mirroring sibling reference fields). No other configuration or production code changed.

### Semantics confirmed by the run (recorded, not assumed)

- **Ambiguous links:** the two `SYN-REQ-DUP` requisition inputs merge during promotion (identity cascade on business identifier; latest `requested_on` 2026-02-04 wins). `SYN-Q-006` is therefore `CONFIRMED` against the merged requisition and `ambiguous_link_count = 0`. An `AMBIGUOUS` curated link state is not reachable through ordinary ingestion while the cascade merges duplicates first.
- **Quote response:** the ambiguous-input quote still counts as eligible for `AVG_QUOTE_RESPONSE_DAYS` (BETA Feb = 3.00), while price variance requires a confirmed PO→requisition link.
- **Stored scale:** aggregate `value` columns are `Numeric(18,4)`; the oracle compares at stored scale while numerator/denominator remain exact.
- **SLA catalog:** resolved SLA version carries the config hash suffix (`1.0.0+…`); the base catalog version is `1.0.0`.
- **BI isolation method:** exercised via a temporary login role member of `bopf_bi_reader` under `SET ROLE` (the SDD 006 pattern), because host→container `pg_hba` routing makes a socket login unreliable in this environment. All 11 views readable; `sourcing`, `platform`, base `agg_*` tables, and all writes denied.

## Execution Evidence

Targeted run (`tests/test_m3_acceptance_e2e.py tests/test_m3_dataset.py tests/test_m3_ground_truth.py`, `BOPF_TEST_DATABASE_URL` set): **21 passed**.

- Ingestion: ERP stream received 59 / valid 58 / quarantined 1 (`SYN-BAD`); supplier-file CSV received 1 / valid 1. Curated supplier identities equal the oracle set, including the source-qualified `SYN-PAIR` pair.
- Refresh: one `SUCCEEDED` run stamped with the fixed cutoff, KPI catalog `1.0.0`, SLA catalog `1.0.0+hash`; freshness endpoint matches.
- Global KPIs: all 11 global codes equal the oracle for all 7 periods (6 MONTH + CUMULATIVE), including counts, exclusions (anchor-missing delivery = 1 per period), unlinked, and warning-included counts. May 2026 is the zero-denominator period (`OTD_RATE`/`AVG_LEAD_TIME_DAYS` null).
- Supplier-scoped KPIs: `AVG_QUOTE_RESPONSE_DAYS`, `PO_SPEND_BY_CURRENCY`, `QUOTE_TO_PO_PRICE_VARIANCE` equal the oracle exactly, including cancelled-only spend exclusion (DELTA Mar 0 spend rows; ALPHA May none) and exactly-one-quote variance (ALPHA Jan 20/100 = 0.2000 stored).
- Scorecards/risks/SLA: per-supplier OTD/lead/delay/quote/spend equal the oracle; seven risk counts equal (late 3, overdue 6, SLA breach 0, quarantined-in-period 0, warning 2, unresolved 2, ambiguous 0). SLA: every case `NOT_APPLICABLE`, applicable denominator 0 (empty catalog) — 42 supplier-period-metric rows per metric.
- Fact derived fields: on-time/lead/delay multiset equals hand-derived dataset expectations, including the missing-`delivered_on` delivery (all nulls).
- Reports: all four types complete with cutoff/catalog/evidence lineage; JSON and CSV exports equal the stored-snapshot projections byte-for-byte; data-quality bundles equal the oracle (warning {quote 1, delivery 1}, unresolved {requisition 1, quote 1}, quarantined {}, ambiguous {} yet see semantics note).
- Validation: `executive_viewer` cannot see the monthly draft (filtered list, 404 detail/export); `operations_manager` validates to `PUBLISHED` with `validated_by`/`validated_at`; executive visibility follows.
- Failure/retry: interrupted refresh (exploding inputs) leaves prior snapshot and succeeded-run set intact, retry succeeds; interrupted report records `FAILED` with `kpi_snapshot = None`, retry completes as revision 2; same-key replays return 200 `created=false` with no new job; new key creates revision 2 / new refresh run; same-cutoff rebuild is byte-identical.
- **Falsification (one-time):** after a clean oracle pass, exactly one `agg_operational_kpis` row (CUMULATIVE `OTD_RATE`) incremented by 1 produced exactly one localized mismatch (`2026-01-02/OTD_RATE`); value restored and oracle passes again.

## Acceptance Matrix (spec §5)

| M3 exit criterion / PIR | Evidence | Result |
|---|---|---|
| 1 — KPIs deterministic from validated data | Steps 1–2, 4; oracle equality, all 14 codes, all periods | Pass |
| 2 — read-only layer & versioned model | BI-role isolation in-suite; SDD 006 contract/D06.1 evidence | Pass |
| 3 — requisition/PO/delivery indicators in analytics & API | Global/tracking KPIs + API equality | Pass |
| 4 — OTD on committed dates; SLA applicable-only | Fact derived fields; empty-catalog `NOT_APPLICABLE` with zero denominator | Pass |
| 5 — traceable periods, cutoffs, versions, evidence refs | Refresh lineage, freshness, report evidence refs | Pass |
| 6 — stakeholder validation of KPIs/SLAs/dashboards | OD-03 record (empty SLA catalog dispositioned), SDD 006 D06.1 record, this acceptance run | Pass — owner sign-off confirmed 2026-12-12 |
| PIR 15 — ground-truth reconciliation | Oracle equality + byte comparisons (exports, API, determinism) | Pass |
| PIR 16 — failure & retry resilience | Interrupted refresh/report, replays, new-key revisions, tamper falsification | Pass |

## Criterion 6 Sign-Off Record

Owner sign-off for M3 exit criterion 6 (stakeholder validation of KPIs, SLAs, and dashboards) **confirmed by the project owner on 2026-12-12**, referencing the OD-03 KPI/SLA catalog review (empty `slas.yaml` dispositioned, catalog `1.0.0`), the SDD 006 Power BI evidence including D06.1 (confirmed 2026-12-12, model side), and this Stage 7 acceptance run. Automated tests do not substitute for this sign-off; it is recorded here as the human decision.

## Quality Gates

- `uv run ruff format --check .` — clean (400 files).
- `uv run ruff check .` — clean.
- `uv run mypy src tests` — clean (271 files).
- `uv run pytest` with `BOPF_TEST_DATABASE_URL` — **1137 passed, 1 deselected**, coverage 93.75% (gate 70% satisfied).

## Accepted Limitations

- XLSX quote stream is emitter-proven by round-trip parse, not ingested in the E2E run (would fork curated quote identity by source).
- `AMBIGUOUS` curated link state is unreachable via ordinary ingestion while the identity cascade merges duplicate business identifiers (see semantics note); the dataset's duplicate-number input deterministically exercises the merge path instead.
- BI isolation verified via `SET ROLE` on a temporary login role rather than a socket login (host→container `pg_hba` routing in this environment).
- The `SYN-BAD` quarantined record's period-scoped quarantined count is 0 in all dataset periods because its `received_at` is the real ingestion time, outside every period including CUMULATIVE.
- Dataset is synthetic evidence for the reference scenario, not production supplier performance.
