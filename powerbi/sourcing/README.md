# Sourcing Analytics — Power BI Semantic Model & Report

Text-only Power BI project (`.pbip` + TMDL + PBIR) for the Sourcing analytics read
models delivered by SDD 003 and reconciled against SDD 005. It is a **consumer** of
the `analytics_sourcing.v_*` views; it holds no business logic.

## Artifact map

| Path | Purpose |
|---|---|
| `contract.yaml` | Single source of truth: every BI view column, its PostgreSQL and model type, and whether the model exposes it. |
| `SourcingAnalytics.pbip` | Power BI project pointer. |
| `SourcingAnalytics.SemanticModel/definition.pbism` | Semantic-model definition properties. |
| `SourcingAnalytics.Report/definition.pbir` | Report definition properties; resolves the semantic model by path. |
| `SourcingAnalytics.SemanticModel/definition/` | TMDL model: `database.tmdl`, `model.tmdl`, `expressions.tmdl` (connection parameters), `relationships.tmdl`, `tables/*.tmdl` (ten view tables plus the calculated `Calendar`). |
| `SourcingAnalytics.Report/definition/` | PBIR report: `report.json` and three pages (`supplierPerformance`, `operationalPerformance`, `managementOverview`). |
| `../../tests/test_powerbi_contract.py` | Contract tests that compare the manifest with the live catalog, TMDL, and PBIR. |

No `.pbix`, `.abf`, `.pbi/`, or `localSettings.json` is committed.

## Connection

Parameters live in `expressions.tmdl` and are edited in Power BI Desktop
(Transform data → Edit parameters), never committed with values that include
secrets:

| Parameter | Default | Meaning |
|---|---|---|
| `BopfHost` | `127.0.0.1` | PostgreSQL host. |
| `BopfPort` | `5432` | PostgreSQL port. |
| `BopfDatabase` | `operations` | Application database. |

Authentication uses a dedicated database login that is a member of the
`bopf_bi_reader` NOLOGIN group role. Provision it once per environment; the role
is view-only by construction (migration `0006`, extended by `0007`):

```sql
CREATE ROLE bopf_bi_user LOGIN PASSWORD '<secret>' IN ROLE bopf_bi_reader;
```

Grant no other privileges. `bopf_bi_reader` can `SELECT` the ten views and nothing
else — not the base tables, not `sourcing.*`, not `platform.*`.

## Model rules

- **Import mode only.** Every table is an Import partition. No DirectQuery.
- **1:1 with the contract.** Each of the ten `analytics_sourcing.v_*` views maps to
  one model table of the same name; only `bi_exposed: true` columns are imported.
- `uuid[]` and `jsonb` columns cannot be imported by the PostgreSQL connector and
  are declared `bi_exposed: false` with reason `connector-unsupported`.
- **Presentation only.** Measures are counts, percentages, labels, and freshness
  values. No DAX, Power Query, or relationship recomputes a KPI, SLA, spend, or
  eligibility rule; those values come from the views unchanged. `Calendar` is a
  date table only (no business calculation).
- `v_dim_suppliers` key column is `id`. Facts and aggregates relate through
  `supplier_id`; the relationship targets `v_dim_suppliers[id]`.

## Refresh governance

- Refresh is **scheduled in the Power BI service at most four times per day**.
- **No event-driven, webhook, or n8n-triggered refresh.** Power BI never initiates
  ingestion or analytics refresh; it only reads the latest completed snapshot.
- The platform does not track Power BI refresh state. `v_data_freshness` reports
  the source refresh cutoff and catalog versions, and the report header shows them.

## D06.1 workstation check — accepted limitation

Power BI Desktop (Store package `Microsoft.MicrosoftPowerBIDesktop 2.160.1233.0`)
is installed on the build workstation. A GUI open-and-refresh of the `.pbip` could
not be performed in this headless execution environment, so the **Desktop visual
check is an accepted limitation**, not a confirmation.

Fallback evidence instead of a manual visual check:

1. `tests/test_powerbi_contract.py` proves the model and report bind only to
   declared views/columns and that the reader role can read every view.
2. The one-period reconciliation below proves the model's source figures match the
   SDD 005 API output for the same refresh run.
3. When a GUI session is available, open `SourcingAnalytics.pbip`, set the
   parameters, and refresh; the model is expected to load without type or
   relationship warnings.

## One-period reconciliation (SDD 005 → SDD 006)

Executed against a fresh analytics snapshot on `bopf_test` (Alembic head
`0008_report_validation_correlation`). The SDD 005 API and the view columns the
model imports returned the same values for the same refresh run:

| Figure | SDD 005 API | `analytics_sourcing` view |
|---|---|---|
| Cumulative KPI rows | 14 | 14 (`v_operational_kpis`, `kpi_code`/`supplier_id`/`value` identical) |
| Supplier OTD rate | `1.0000` | `1.0000` (`v_supplier_performance`) |
| Average lead time (days) | `8.0000` | `8.0000` |
| Average quote response (days) | `3.0000` | `3.0000` |
| Spend by currency | `{"EUR": "120.0000"}` | `{"EUR": "120.0000"}` |
| KPI catalog version | `1.0.0` | `1.0.0` (`v_data_freshness`) |
| SLA catalog version | `1.0.0+da506c8a9c8a` | `1.0.0+da506c8a9c8a` |

Data cutoff and completion timestamps matched to the microsecond (formatting
differs only in timezone rendering). The refresh run ID was
`81a7736a-b9f9-4434-9fdd-922d2f3a7b71`.

See `reports/docs/phases/m3/verification/006_powerbi_verification.md` for the
captured run. The contract tests confirm the model reads exactly those columns.
