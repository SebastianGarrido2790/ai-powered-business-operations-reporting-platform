# M3 — Stage 2: Sourcing KPI & SLA Engine

**Phase:** M3 — Business Intelligence
**Stage:** 2
**SDD:** `002-sourcing-kpi-and-sla-engine`
**Implementation date:** 2026-11-28
**Status:** Implementation complete; OD-03 owner sign-off recorded — Stage 2 gate closed
**Authorization:** M3 implementation authorized 2026-11-25; Stage 2 changes committed under operation-scoped authorization (`1a1cf12`, `fbfaded`, `6882e49`).

---

## 1. Scope Delivered

| Area | Delivered |
|---|---|
| Catalog | Closed `KPI_CATALOG_VERSION = "1.0.0"` with 14 definitions, import-time count/uniqueness assertions, owner/unit/grain/population/formula text |
| Inputs | `KpiInputsSnapshot.from_curated(...)` over the five curated entity collections; no ORM, session, clock, network, or filesystem access |
| Derived facts | `is_on_time`, `lead_time_days`, `delay_days`, `is_pending`, `is_overdue`, `quote_response_days` |
| Delivery KPIs | `OTD_RATE`, `AVG_LEAD_TIME_DAYS`, `AVG_DELIVERY_DELAY_DAYS`, `LATE_DELIVERY_COUNT` |
| Tracking KPIs | `OPEN_REQUISITION_COUNT`, `OPEN_REQUISITION_UNKNOWN_COUNT`, `PENDING_PO_COUNT`, `PENDING_PO_UNKNOWN_COUNT`, `OVERDUE_PO_COUNT` |
| Supplier KPIs | `AVG_QUOTE_RESPONSE_DAYS`, `PO_SPEND_BY_CURRENCY`, `QUOTE_TO_PO_PRICE_VARIANCE`, one result per `(supplier, currency)` for the last two |
| SLA evaluation | One case per `(supplier, metric, period)` through SDD 001 `SlaCatalog.resolve(...)`; `COMPLIANT`/`BREACH`/`NOT_APPLICABLE`/`UNMEASURABLE`; supplier identity carried on each case |
| SLA KPIs | `SLA_COMPLIANCE_RATE` and `SLA_BREACH_COUNT` with separate `SlaCoverage` |
| Data quality | `DataQualitySummary` component counts; never represented as a numerator/denominator KPI |
| Risk | Seven read-only `OperationalRiskSummary` indicators with 100-ID evidence caps and truncation flags |
| Composition | `evaluate(...)` / `KPIEngine.evaluate(...)` returning a frozen `KpiBundle`; period and cutoff validated before calculation |
| Tests | 61 KPI tests across nine files plus `tests/support/kpi_cases.py` |

No schema, migration, table, route, manifest capability, permission, setting, health facet, report, analytics table, or Power BI artifact was added.

---

## 2. OD-03 KPI & SLA Catalog Review Record

**Review artifact:** this section, per SDD 002 Task 6.4 and plan §1.12.
**Catalog version:** `KPI_CATALOG_VERSION = "1.0.0"` (14 KPIs).
**Review date:** 2026-11-28.
**Participants:** implementation agent (presenter); project owner (sign-off authority).
**Outcome:** **Approved as-is** — all 14 KPI definitions ratified; no business SLA rules supplied, so `config/sourcing/slas.yaml` remains empty.

### 2.1 Method

The closed catalog in `src/app/modules/sourcing/kpi/catalog.py` was compared against spec §4.3, §5, and §6. This is a business-contract review: it confirms formula, population, grain, owner, denominator, and edge-case semantics. Predicate correctness and positive/negative/boundary coverage are verified separately by the KPI test suite in Section 4.

### 2.2 Reviewed catalog

| # | Code | Grain | Owner | Population | Value and denominator | Decision |
|---|---|---|---|---|---|---|
| 1 | `OTD_RATE` | global | Head of Procurement / Sourcing | Confirmed PO link; non-null `delivered_on`, `committed_delivery_date`, `ordered_on`; `delivered_on >= ordered_on` | On-time count / eligible deliveries; 6 dp | Approved |
| 2 | `AVG_LEAD_TIME_DAYS` | global | Head of Procurement / Sourcing | Confirmed PO link; non-null `ordered_on` and `delivered_on`; non-negative chronology | Sum of days / eligible deliveries; 2 dp | Approved |
| 3 | `AVG_DELIVERY_DELAY_DAYS` | global | Head of Procurement / Sourcing | Late subset of the OTD population | Sum of delay days / late deliveries; 2 dp | Approved |
| 4 | `LATE_DELIVERY_COUNT` | global | Head of Procurement / Sourcing | Late subset of the OTD population | Late delivery count; no denominator | Approved |
| 5 | `SLA_COMPLIANCE_RATE` | global | BI / Data Analyst | Applicable and measurable SLA cases | Compliant / (Compliant + Breach); 6 dp | Approved |
| 6 | `SLA_BREACH_COUNT` | global | BI / Data Analyst | Same applicable measurable cases | Breach count; no denominator | Approved |
| 7 | `OPEN_REQUISITION_COUNT` | global | Head of Procurement / Sourcing | Requisitions with `status = 'OPEN'` | Count; no denominator | Approved |
| 8 | `OPEN_REQUISITION_UNKNOWN_COUNT` | global | Head of Procurement / Sourcing | Requisitions with null status and no confirmed linked PO | Count; no denominator | Approved |
| 9 | `PENDING_PO_COUNT` | global | Head of Procurement / Sourcing | POs with status `OPEN` or `PARTIALLY_DELIVERED` | Count; no denominator | Approved |
| 10 | `PENDING_PO_UNKNOWN_COUNT` | global | Head of Procurement / Sourcing | POs with null status and no confirmed linked delivery | Count; no denominator | Approved |
| 11 | `OVERDUE_PO_COUNT` | global | Head of Procurement / Sourcing | Pending POs with `committed_delivery_date < cutoff_date` | Count; no denominator | Approved |
| 12 | `AVG_QUOTE_RESPONSE_DAYS` | supplier | Head of Procurement / Sourcing | Confirmed requisition link; non-null dates; non-negative response | Sum of days / eligible quotes; 2 dp | Approved |
| 13 | `PO_SPEND_BY_CURRENCY` | supplier + currency | Head of Procurement / Sourcing | Non-null amount and valid currency; status not `CANCELLED` | Sum of amounts; 4 dp; no denominator | Approved |
| 14 | `QUOTE_TO_PO_PRICE_VARIANCE` | supplier + currency | Head of Procurement / Sourcing | Confirmed requisition/supplier links; exactly one matching quote | Sum of `(PO - quote)` / sum of quote amounts; 6 dp | Approved |

`DATA_QUALITY_ISSUE_SUMMARY` remains a composite of four grouped counts, not a catalog KPI. It is exposed as `DataQualitySummary` in the bundle.

### 2.3 Edge-case decisions recorded

1. `VALID` and `WARNING` rows are eligible. `WARNING` rows are included and counted in `warning_included_count`.
2. Rows with null required dates and negative chronology are excluded and counted in `excluded_unmeasurable_count`; they never become zero.
3. `UNRESOLVED`/`AMBIGUOUS` linked rows are excluded and counted in `unlinked_count`.
4. Zero denominators produce `value = null` for rates and averages; counts and sums use `value = numerator` with a null denominator.
5. Monetary KPIs never sum across currencies and never apply FX. Invalid or missing currency is unmeasurable.
6. Price variance with zero or multiple matching quotes is unmeasurable; no quote is chosen.
7. SLA rate and breach count exclude both `NOT_APPLICABLE` and `UNMEASURABLE`; coverage is reported separately.
8. Supplier rules precede category rules through SDD 001; no default target is inferred.
9. OTD is evaluated at delivery grain; multiple deliveries per PO are independent. Following plan §1.15, `ordered_on` is required so negative chronology can be rejected.

### 2.4 SLA rule content

No business SLA target, category, or supplier rule was supplied or inferred. `config/sourcing/slas.yaml` therefore remains the empty committed catalog from SDD 001. Every SLA case currently resolves to `NOT_APPLICABLE`, and `SLA_COMPLIANCE_RATE` has a zero denominator. This is recorded as an open dependency, not a defect (plan §1.12).

**Sign-off:** _Approved by the project owner on 2026-11-28 (provisional MVP sign-off)._ The catalog is ratified as recorded and the empty `slas.yaml` is confirmed. Later rule changes require a new catalog version and a new recorded review.

---

## 3. Gate Evidence

| Gate | Result | Evidence |
|---|---|---|
| Exactly 14 unique KPIs; composite excluded | Passed | `tests/test_sourcing_kpi_catalog.py` |
| Every definition carries owner, unit, grain, population, formula | Passed | `tests/test_sourcing_kpi_catalog.py` |
| OTD boundary, late, multi-delivery, missing dates, negative chronology | Passed | `tests/test_sourcing_kpi_delivery.py` |
| Tracking statuses, unknown counters, overdue cutoff boundary | Passed | `tests/test_sourcing_kpi_tracking.py` |
| Per-currency spend and variance; zero/two quotes; mismatch | Passed | `tests/test_sourcing_kpi_supplier.py` |
| Supplier-over-category SLA precedence, inclusive windows, all four statuses | Passed | `tests/test_sourcing_kpi_sla.py` |
| SLA rate denominator and breach count exclude non-measurable cases | Passed | `tests/test_sourcing_kpi_sla.py` |
| Seven risk indicators, 100-ID cap, no lifecycle state | Passed | `tests/test_sourcing_kpi_risk.py` |
| Shuffled input and repeated calls are identical | Passed | `tests/test_sourcing_kpi_engine.py` |
| Period start/end/cutoff validation | Passed | `tests/test_sourcing_kpi_engine.py` |
| No session, clock, filesystem, or network dependency | Passed | `tests/test_sourcing_kpi_engine.py::test_package_has_no_session_clock_or_filesystem_dependency` |
| No schema/config/route/report/BI artifact | Passed | `git status` shows only the KPI package and KPI tests; `git diff` is empty |
| OD-03 owner sign-off | Passed | Section 2.4; project owner approved 2026-11-28 |

---

## 4. Quality Gates

| Command | Result |
|---|---|
| `uv run ruff format --check .` | `342 files already formatted` |
| `uv run ruff check .` | `All checks passed!` |
| `uv run mypy src tests` | `Success: no issues found in 222 source files` |
| `uv run pytest` (default, PostgreSQL-gated tests skipped) | `846 passed, 134 skipped`; coverage `86.87%` |
| `uv run pytest` with `BOPF_TEST_DATABASE_URL` (`bopf_test`) | **Not run** — Docker Desktop is stopped on this workstation, so `bopf_test` was unreachable |

The KPI package adds no database access, so the PostgreSQL-gated suite does not exercise it. The default suite includes all KPI tests.

---

## 5. Implementation Notes

### Naming

`tasks.md` predates the approved plan’s final contract names. The implementation uses `KpiInputsSnapshot` and `SlaEvaluation`; spec §6 names `SlaEvaluation`. No `KpiInputs` or `SlaCaseResult` alias is exported, to keep one public name per contract.

### Data-quality evidence

`QualitySnapshot` carries counts by entity type and no record IDs. The data-quality risk indicators therefore report counts with empty evidence lists. This is a deliberate input-contract limitation; adding IDs would require a later approved change to the snapshot contract.

### Invalid currency

A monetary row with a missing or invalid currency is excluded as unmeasurable. Because no valid currency exists, the exclusion is reported under the `(supplier, null)` partition rather than being silently dropped or converted.

---

## 6. Limitations and Residual Risks

| Item | Status |
|---|---|
| OD-03 owner sign-off | Approved 2026-11-28 (provisional MVP sign-off) |
| Business SLA rules | Intentionally absent; `slas.yaml` stays empty until approved rules exist |
| PostgreSQL integration run | Not executed; Docker Desktop stopped |
| Data-quality evidence IDs | Unavailable by contract; counts only |
| `001` coverage/refresh qualification and Power BI artifacts | Out of scope; later M3 stages |

---

## 7. Files Changed

**Source (new package)**
`src/app/modules/sourcing/kpi/__init__.py`, `catalog.py`, `engine.py`, `errors.py`, `facts.py`, `inputs.py`, `metrics.py`, `risk.py`, `sla.py`, `types.py`

**Tests (new)**
`tests/support/kpi_cases.py`, `tests/test_sourcing_kpi_catalog.py`, `tests/test_sourcing_kpi_inputs.py`, `tests/test_sourcing_kpi_facts.py`, `tests/test_sourcing_kpi_delivery.py`, `tests/test_sourcing_kpi_tracking.py`, `tests/test_sourcing_kpi_supplier.py`, `tests/test_sourcing_kpi_sla.py`, `tests/test_sourcing_kpi_risk.py`, `tests/test_sourcing_kpi_engine.py`

**Unchanged**
`config/sourcing/slas.yaml` remains empty; no migration, route, manifest, permission, setting, or report file changed.

