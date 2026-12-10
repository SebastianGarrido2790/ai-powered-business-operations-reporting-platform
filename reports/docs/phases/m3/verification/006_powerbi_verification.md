# M3 Stage 6 Verification: Power BI Semantic Model & Contract Tests

**SDD:** `006-powerbi-semantic-model-and-dashboards`  
**Date:** 2026-12-10  
**Status:** Implementation and PostgreSQL verification passed; D06.1 recorded as an accepted headless limitation. Changes remain uncommitted.  
**Database:** PostgreSQL 16.15, local `bopf_test` on `127.0.0.1:5433`; Alembic head `0008_report_validation_correlation`.  
**Power BI Desktop:** Store package `Microsoft.MicrosoftPowerBIDesktop 2.160.1233.0` installed; GUI open/refresh unavailable in this environment.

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
| D06.1 outcome recorded | `README.md` §D06.1 — **accepted limitation** |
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

**Accepted limitation.** Power BI Desktop is installed, but this execution
environment has no GUI session to open and refresh the `.pbip`. Fallback evidence:
contract tests prove the model and report bind only to declared views/columns and
the reader role can read every view; the reconciliation above proves the imported
columns match the SDD 005 figures. When a GUI session is available, open the
`.pbip`, set parameters, and refresh; no type or relationship warnings are
expected.

Residual risks:

- PBIR files are hand-authored and structurally validated by the contract tests,
  but visual layout and rendering are not proven without Desktop.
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

No commit or push was performed.
