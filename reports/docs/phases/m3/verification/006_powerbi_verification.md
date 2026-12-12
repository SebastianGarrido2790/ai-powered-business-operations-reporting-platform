# M3 Stage 6 Verification: Power BI Semantic Model & Contract Tests

**SDD:** `006-powerbi-semantic-model-and-dashboards`  
**Date:** 2026-12-10  
**Status:** Implementation and PostgreSQL verification passed. D06.1 confirmed 2026-12-12 in a Desktop GUI session via the Power BI Authoring MCP (model side); report-page rendering noted under D06.1 below.  
**Database:** PostgreSQL 16.15, local `bopf_test` on `127.0.0.1:5433`; Alembic head `0008_report_validation_correlation`.  
**Power BI Desktop:** Store package `Microsoft.MicrosoftPowerBIDesktop 2.160.1233.0`; GUI open/refresh performed 2026-12-12 (interactive console session).

## Delivered

- `powerbi/sourcing/SourcingAnalytics.pbip`, TMDL semantic model, and three PBIR pages (`Supplier Performance`, `Operational Performance`, `Management Overview`).
- `powerbi/sourcing/contract.yaml` declaring all ten `analytics_sourcing.v_*` views and every column with `source_type`, `model_type`, and `bi_exposed`; `uuid[]`/`jsonb` excluded as `connector-unsupported`, unused scalars as `not-needed`.
- Ten view tables in Import mode plus a calculated `Calendar` date table; supplier and calendar relationships; presentation-only measures.
- `powerbi/sourcing/README.md` with artifact map, connection parameters, `bopf_bi_user` provisioning, refresh governance, D06.1 outcome, and reconciliation figures.
- `tests/support/powerbi_contract.py` (manifest Pydantic model, TMDL/PBIR parsers, drift helpers) and `tests/test_powerbi_contract.py`.
- `.gitignore` excludes `.pbi/`, `*.abf`, `*.pbix`, and `localSettings.json`; `powerbi/dashboards/.gitkeep` removed.
- No changes to `src/` or `database/migrations/`.

## Requirements Mapping

| Spec acceptance criterion | Evidence |
|---|---|
| `.pbip`, TMDL, three PBIR pages, `contract.yaml`, `README.md`; no `.pbix`/secret | `test_artifacts_are_present_and_no_binary_or_local_state`, `test_gitignore_excludes_user_local_powerbi_state` |
| Import mode; every table maps 1:1 to a `v_*` view | `test_tmdl_uses_import_mode_only`, `test_tmdl_matches_the_manifest` |
| All ten views referenced; no `sourcing`/`platform` object | `test_manifest_declares_the_ten_bi_views`, `test_drift_base_table_reference_is_reported` |
| `contract.yaml` declares columns/types; evidence arrays excluded | `test_declared_columns_match_database`, `test_excluded_columns_carry_a_reason` |
| No DAX re-derives a platform business rule | `test_model_has_no_business_rule_calculations`; measures are counts, percentages, labels, freshness only |
| Three pages with Blueprint §8 visuals and freshness card | `test_pbir_pages_and_fields_resolve`, `test_every_page_shows_freshness` |
| Contract tests pass under `bopf_bi_reader` and fail on drift | `test_bi_reader_*`, `test_drift_*` |
| D06.1 outcome recorded | `README.md` §D06.1 — **confirmed (model)**, 2026-12-12 |
| One-period figures reconcile with SDD 005 | Reconciliation below |
| Refresh cadence and no event-driven refresh documented | `README.md` §Refresh governance |
| Quality gates pass | Gate results below |

## Contract Test Evidence

Targeted run with `BOPF_TEST_DATABASE_URL` set: **17 passed**.

Without `BOPF_TEST_DATABASE_URL`: **11 passed, 6 skipped** — the manifest, TMDL,
PBIR, artifact, and pure drift checks still run, and only the catalog/role tests
skip.

Drift coverage: a removed view, a renamed column, a retyped column, and a
`sourcing.`/`platform.` partition reference are each reported by the drift helpers
rather than passing silently.

## One-Period Reconciliation

Fresh analytics snapshot (`refresh_run_id
81a7736a-b9f9-4434-9fdd-922d2f3a7b71`), then SDD 005 API read and direct view
read for the same run:

| Figure | SDD 005 API | View |
|---|---|---|
| Cumulative KPI rows | 14 | 14 — identical `kpi_code`/`supplier_id`/`value` |
| Supplier OTD rate | `1.0000` | `1.0000` |
| Average lead time (days) | `8.0000` | `8.0000` |
| Average quote response (days) | `3.0000` | `3.0000` |
| Spend by currency | `{"EUR": "120.0000"}` | `{"EUR": "120.0000"}` |
| KPI catalog version | `1.0.0` | `1.0.0` |
| SLA catalog version | `1.0.0+da506c8a9c8a` | `1.0.0+da506c8a9c8a` |

Data cutoff and completion timestamps matched to the microsecond (timezone
rendering differs only in format).

## Quality Gates

| Check | Result |
|---|---|
| `uv run ruff format --check .` | 395 files already formatted |
| `uv run ruff check .` | All checks passed |
| `uv run mypy src tests` | Success, no issues in 266 source files |
| `uv run pytest -q` (with `BOPF_TEST_DATABASE_URL`) | **1116 passed, 1 deselected**, 52 warnings; coverage **93.29%** (161.69 s) |

## D06.1 Outcome and Limitations

**Confirmed (semantic model), 2026-12-12.** `SourcingAnalytics.pbip` was opened
in Power BI Desktop `2.160.1233.0` (interactive console session) and refreshed.
The model loads without type or relationship errors: 10 view tables plus
`Calendar`, 14 measures, 14 relationships, all Import mode. Local-check
parameters were overridden in-session only (`127.0.0.1:5433` / `bopf_test`, user
`bopf_bi_user`); committed defaults remain `127.0.0.1:5432` / `operations`.
Refresh loaded 149 `v_operational_kpis` rows; DAX against the live Desktop model
(via the official Power BI Authoring MCP) returned the reconciled SDD 005 values
above, including catalog versions `1.0.0` and `1.0.0+da506c8a9c8a`. `SLA
Compliance %` is blank at total level because the data holds only a
`NOT_APPLICABLE` case (`eligible_count = 0`); correct by design.

Report pages: saving in Desktop converts the report from PBIR to PBIR-Legacy and
drops the hand-authored pages (observed: one blank page). Do not commit a Desktop
save; the PBIR under `SourcingAnalytics.Report/definition/` remains the authored
source of truth and its bindings are verified by the contract tests. A
clean-session visual pass over the three pages is a follow-up.

Residual risks:

- Report-page visual rendering in Desktop is not captured evidence; contract
  tests prove bindings, not pixels.
- `Calendar` uses a calculated partition; contract tests verify it is the only
  calculated table, but its date coverage depends on the fact views' month range.
- No Power BI service refresh schedule is configured by this stage; the
  ≤ 4×/day cadence is a documented operational policy.

## Commands

```powershell
$env:BOPF_TEST_DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:5433/bopf_test"
uv run pytest tests/test_powerbi_contract.py -q
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run pytest -q
```

Stage 6 artifacts were committed and pushed 2026-12-10. D06.1 follow-up
(Desktop-open fixes + this outcome record) committed 2026-12-12.
