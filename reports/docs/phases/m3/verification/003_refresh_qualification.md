# M3 — Stage 3: Analytics Read Models & Refresh — Qualification Evidence

**Phase:** M3 — Business Intelligence  
**Stage:** 3  
**SDD:** `003-analytics-read-models-and-refresh`  
**Implementation date:** 2026-11-29 to 2026-11-30  
**Status:** Implementation complete; 100k qualification gate passed against PostgreSQL 16. Stage 3 remains uncommitted pending operation-scoped commit/push authorization.  
**Gate decision:** M3-D04.1 **confirmed as full rebuild** — refresh within the 240 s budget and BI reads within 2 s. The recorded 60 s target was missed; see §5.

---

## 1. Gate Configuration

| Item | Value |
|---|---|
| PostgreSQL | 16 (local Docker stack, published on host port `5433`) |
| Database | `bopf_test` on `127.0.0.1:5433` |
| Test module | `tests/test_sourcing_analytics_qualification.py` (marker `qualification`) |
| Execution | `BOPF_TEST_DATABASE_URL=... uv run pytest tests/test_sourcing_analytics_qualification.py -m qualification` |
| Default suite | Qualification is excluded by `addopts = "-m 'not qualification'"`; it is not part of the default run |
| Rows generated | 2,000 suppliers + 18,000 requisitions + 25,000 quotes + 25,000 purchase orders + 30,000 deliveries = **100,000** |
| Cutoff | `2026-12-31T23:59:00+00:00` supplied in the job payload |
| SLA catalog | Two rules: supplier-scoped `OTD_RATE` (target `0.9`) and category-scoped `MAX_LEAD_TIME_DAYS` (target `10`) |
| Budget | `sourcing_analytics_refresh_budget_seconds = 240` |

The rows are linked with realistic density: requisitions and quotes share suppliers and requisitions; purchase orders link requisitions; deliveries link purchase orders. Timestamps span all twelve 2026 month buckets.

---

## 2. Timed Refresh Result

| Metric | Result | Condition |
|---|---|---|
| Input generation (in memory) | 1.449 s | Informational |
| Refresh wall clock with concurrent probe load | **84.111 s** | ≤ 240 s budget — **passed** |
| Refresh wall clock, no concurrent probes (phase profile) | 71.4 s (34.7 s evaluation + 3.0 s row build + 33.7 s snapshot replace) | Recorded target ≤ 60 s — **missed** |
| Snapshot rows written | 263,144 (facts 100,000; dimensions 2,000; KPI 78,143; supplier performance 26,000; SLA 78,000; risk 1) | Informational |

Row counts for the five curated entity types matched the generated counts exactly.

### 2.1 Concurrent BI view latency during the refresh

Every view was queried continuously on separate connections while the refresh transaction was open. Slowest observed latency per view:

| View | Max latency (s) |
|---|---|
| `v_dim_suppliers` | 0.3911 |
| `v_fact_requisitions` | 0.3479 |
| `v_fact_quotes` | 0.2416 |
| `v_fact_purchase_orders` | 0.2562 |
| `v_fact_deliveries` | 0.2242 |
| `v_operational_kpis` | 0.3689 |
| `v_supplier_performance` | 0.2865 |
| `v_sla_compliance` | 0.1852 |
| `v_operational_risks` | 0.2178 |
| `v_data_freshness` | 0.3251 |

Slowest view: `v_dim_suppliers`, **0.3911 s** — under the 2 s target. MVCC kept the prior snapshot readable throughout; no read blocked on the rebuild.

### 2.2 Concurrent ingestion

A `platform.jobs` row and a `sourcing.ingestion_runs` row were committed in their own transaction while the refresh ran. The transaction completed without deadlock or timeout, and overlapped the refresh (`overlapped: true`). The refresh writes only `analytics_sourcing`; ingestion writes `sourcing` and `platform`, so no lock conflict occurs by design.

---

## 3. Query Plans

Measured after the refresh with `EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT)`.

### 3.1 `SELECT kpi_code, period_kind, value FROM analytics_sourcing.v_operational_kpis`

```
Seq Scan on agg_operational_kpis a  (cost=0.00..3196.80 rows=82880 width=34)
  (actual time=0.010..12.637 rows=78143 loops=1)
  Buffers: shared hit=2368
Planning Time: 0.202 ms
Execution Time: 14.950 ms
```

### 3.2 `SELECT kpi_code, period_kind, value FROM analytics_sourcing.v_operational_kpis WHERE supplier_id = <uuid>`

```
Seq Scan on agg_operational_kpis a  (cost=0.00..3404.00 rows=41 width=34)
  (actual time=0.015..8.545 rows=39 loops=1)
  Filter: (supplier_id = '<uuid>'::uuid)
  Rows Removed by Filter: 78104
  Buffers: shared hit=2368
Planning Time: 0.172 ms
Execution Time: 8.579 ms
```

Controller view reads complete in 15 ms or less at 100k rows. The filtered read uses a sequential scan at this size; the migration's grain indexes are available for selective filters and for replace/upsert paths.

---

## 4. Budget Breach Found and Authorized Fix

The first gate execution failed the 240 s budget at 252 s. Phase profiling attributed **215 s** to SDD 002 `_quote_to_po_variance`, which scanned every quote for every purchase order (O(n²)). The project owner authorized a behavior-preserving Stage 2 index on 2026-11-29.

Change: `src/app/modules/sourcing/kpi/metrics.py` builds `quotes_by_link` once per evaluation over `(requisition_id, supplier_id, currency)` and scans only that partition. Predicates and outputs are unchanged; both sides of the match share the indexed curated fields.

| Measurement | Before | After |
|---|---|---|
| `_quote_to_po_variance`, full-period evaluation | 79.36 s | 0.15 s |
| Full-period `evaluate` | ~82 s | ~3.2 s |
| Gate refresh wall clock | 252 s (budget exceeded) | 84.1 s with probe load; 71.4 s baseline |

Regression tests added in `tests/test_sourcing_kpi_supplier.py`: a non-matching supplier quote is excluded, and a 15,000 × 15,000 snapshot completes under 10 s.

---

## 5. Residual Risk — 60 s Target Missed

The spec records a 60 s target and a 240 s budget as the reopen condition. The gate passes the budget and the 2 s read target, so M3-D04.1 is confirmed rather than reopened. The measured 71.4 s baseline misses the aspirational 60 s target by 11.4 s (84.1 s under the aggressive continuous view probe).

Remaining cost is split almost evenly between evaluation (34.7 s, dominated by thirteen period evaluations) and snapshot replacement (33.7 s for 263k rows across ten tables). Follow-up options, not implemented in this pass because they exceed the authorized change:

1. Index supplier identity once per evaluation instead of scanning 2,000 suppliers per supplier result.
2. Tune bulk-insert batch size above 1,000 and review index maintenance during replace.
3. Evaluate periods from a shared per-month accumulator rather than re-scanning the snapshot.

None of these would change KPI or SLA semantics; each requires a separately authorized change.

---

## 6. Quality Gates

| Command | Result |
|---|---|
| `uv run ruff format --check .` | `358 files already formatted` |
| `uv run ruff check .` | `All checks passed!` |
| `uv run mypy src tests` | `Success: no issues found in 236 source files` |
| `uv run pytest` with `BOPF_TEST_DATABASE_URL` | **1028 passed, 1 deselected** (qualification), 35 warnings; coverage **93.91%** |
| Qualification gate | **1 passed**, 86.4 s including setup and plans |

The GraphQL/DAX/report surfaces, module manifest, permissions, and routes are unchanged.

---

## 7. Limitations and Skipped Checks

| Item | Status |
|---|---|
| Concurrent-refresh retry/lock evidence | Covered by `tests/test_sourcing_analytics_store.py` and handler tests, not repeated in the timed gate |
| BI reader role negative tests | Covered by `tests/test_sourcing_analytics_views.py` (SELECT on views, denial on base tables, no DDL) |
| Adversarial fresh-context review | Not requested for this pass; changes are additive with deterministic tests and no auth boundary change |
| Qualification under CI hardware | Run only on the local Docker PostgreSQL 16 stack |
| Commit/push | Deliberately not performed; awaiting review |

---

## 8. Files Exercised

**Source:** `src/app/modules/sourcing/analytics/{__init__,handler,inputs,rows,store,tables}.py`; `src/app/modules/sourcing/module.py`; `src/app/modules/sourcing/config/settings.py`; `src/app/modules/sourcing/kpi/metrics.py` (authorized O(n²) fix); `database/migrations/versions/0006_analytics_sourcing_schema.py`

**Tests:** `tests/support/analytics_cases.py`, `tests/test_sourcing_analytics_{migration,store,inputs,rows,refresh,views,registration,qualification}.py`, plus head expectations in `tests/test_sourcing_migrations.py`, `tests/test_database.py`, `tests/test_persistence_migrations.py`, and the Stage 2 variance regression tests.

**Evidence source:** successful gate run on 2026-11-30; `QUALIFICATION_REPORT` printed by the qualification module.
