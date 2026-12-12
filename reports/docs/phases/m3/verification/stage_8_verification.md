# M3 — Stage 8: ADR Consolidation & Phase Sign-Off

**Phase:** M3 — Business Intelligence
**Stage:** 8
**Verification date:** 2026-12-12
**Status:** **PASSED** — reconciliation, ADR review, Post-Implementation Review, quality gates, and explicit project-owner M3 sign-off completed 2026-12-12
**Scope:** Stage 8 in [`execution_plan.md`](../execution_plan.md) §"Stage 8 — ADR Consolidation & Phase Sign-Off" and the PIR, ADR, and closure requirements in [`implementation_plan.md`](../implementation_plan.md) §8–§10.

---

## 1. Baseline identity

| Item | Value |
|---|---|
| Branch | `main`, tracking `origin/main` |
| Starting HEAD for Stage 8 | `235844c` — `docs(m3): update Stage 7 status to "PASSED"` |
| Working tree before Stage 8 edits | Clean; `HEAD == origin/main` |
| M3 start baseline | `c9b0027` (recorded in `implementation_plan.md` §2.1) |
| Test database | `postgresql+psycopg://postgres:***@127.0.0.1:5433/bopf_test` (disposable; never `operations`) |
| Stages 0–7 | All passed with records under `verification/` |

---

## 2. Reconciliation method and evidence index

1. Every approved decision in `implementation_plan.md` §9 was traced to the code, configuration, migration, and tests that realize it.
2. Every stage record (0–7) was checked for gate status, findings, and accepted exceptions.
3. The six applicable ADRs were reviewed against the realized implementation and annotated with M3 status notes in `system_design.md`.
4. All 18 PIR areas were evaluated against concrete suites and artifacts and recorded in `implementation_plan.md` §8.2; findings are dispositioned in §8.3.
5. The six M3 exit criteria were mapped to reproducible evidence.
6. Residual risks and deferred items were dispositioned explicitly (§7).
7. Fresh quality gates were executed at Stage 8 entry; all Stage 8 edits are documentation-only.

No implementation, schema, route, permission, configuration, or dependency changed during Stage 8.

The execution-plan §8 checklist names `stage_N_verification.md` for every stage, while some records were filed under descriptive names. The mapping is exact and complete:

| Stage | Checklist name | Filed record |
|---|---|---|
| 0 | `stage_0_verification.md` | same |
| 1 | `stage_1_verification.md` | `001_analytics_inputs_verification.md` |
| 2 | `stage_2_verification.md` + OD-03 record | `002_kpi_sla_catalog_review.md` (§2 holds the OD-03 review) |
| 3 | `stage_3_verification.md` + `003_refresh_qualification.md` | `003_refresh_qualification.md` (isolation and snapshot evidence there by reference to the view/store suites, §7) |
| 4 | `stage_4_verification.md` | same |
| 5 | `stage_5_verification.md` | same |
| 6 | `stage_6_verification.md` + Power BI D06.1 record | `006_powerbi_verification.md` and `powerbi/sourcing/README.md` |
| 7 | `007_acceptance_verification.md` | same |
| 8 | `stage_8_verification.md` | this record |

No record was renamed, so no cross-reference broke; the variance is accepted as F-08.

---

## 3. Decision reconciliation

All 16 decision entries (`M3-D01`–`M3-D08`, including `D02.1`, `D03.1`, `D04.1`, `D04.2`, `D05.1`, `D05.2`, `D06.1`, `D07.1`) are recorded as **Implemented / Verified** in `implementation_plan.md` §9.

| Decision | Outcome | Primary verification |
|---|---|---|
| M3-D01 | `core/reporting/` contract with no Sourcing or database import; KPI math stays in Sourcing | `test_core_reporting.py`; PIR 1 |
| M3-D02 | `0005` additive nullable columns and validation mappings | Migration suite; PIR 2 |
| M3-D02.1 | `SlaCatalog` with startup validation; empty catalog → `NOT_APPLICABLE` | Stage 1 record; Stage 7 SLA cases; PIR 3 |
| M3-D03 | Closed `KPI_CATALOG_VERSION 1.0.0`, 14 codes, OD-03 approved | `test_sourcing_kpi_*`; `002_kpi_sla_catalog_review.md`; PIR 4 |
| M3-D03.1 | Counts, currency partitions, supplier grain | KPI suites; Stage 7 oracle; PIR 5 |
| M3-D04 | `0006` `analytics_sourcing`, lineage, freshness, no write-back | Migration/refresh suites; PIR 6 |
| M3-D04.1 | 100k qualification inside the 240 s budget | `003_refresh_qualification.md` (71.4 s); PIR 7 |
| M3-D04.2 | `bopf_bi_reader` view-only, all other access denied | `test_sourcing_analytics_views.py`; Stage 7 `SET ROLE`; PIR 8 |
| M3-D05 | Four report types in the worker, immutable snapshots, null `narrative` | Reporting suites; Stage 7; PIR 9 |
| M3-D05.1 | Same-key replay and new-key revisions | `test_sourcing_reporting_submission.py`; Stage 7; PIR 10 |
| M3-D05.2 | Seven read-only risk indicators; no exception tables | Risk KPI/view tests; PIR 11 |
| M3-D06 | `.pbip`/TMDL/PBIR and `contract.yaml` with drift detection | `test_powerbi_contract.py`; PIR 12 |
| M3-D06.1 | Desktop model refresh and DAX reconciliation | `006_powerbi_verification.md`; PIR 12 |
| M3-D07 | Nine routes, envelope, correlation, bounded pagination | API suites; PIR 13 |
| M3-D07.1 | Manifest `0.4.0`, RBAC matrix, draft isolation | Manifest/permission suites; Stage 7; PIR 14 |
| M3-D08 | Scope boundaries upheld | §8 of this record; PIR 18 |

**Result:** no decision is unimplemented, contradicted, or silently reinterpreted. Both conditional approvals (`D04.1`, `D06.1`) have their conditions satisfied; no approved amendment was needed during M3.

---

## 4. ADR review

| ADR | Realization in M3 | Deviation? | Disposition |
|---|---|---|---|
| ADR-002 — Domain-Oriented Modules | Sourcing owns KPI catalog, read models, refresh, reports, and the nine routes; Core owns only the neutral reporting contract | None | Accurate; M3 status note added |
| ADR-003 — PostgreSQL Primary Database | `analytics_sourcing` via `0006`; `report_runs` via `0007`; validation correlation via `0008`; operator-invoked migrations | None | Accurate; M3 status note added |
| ADR-005 — Independent Worker | Refresh and report generation are worker-only handlers; API submits durable jobs | None | Accurate; M3 status note added |
| ADR-009 — Deterministic Business Decisions | All KPI/SLA/risk rules deterministic under a closed catalog; human validation for publication; no LLM/ML input | None | Accurate; M3 status note added |
| ADR-010 — Curated Analytical Read Models | `analytics_sourcing` tables plus eleven views; `bopf_bi_reader` is view-only; Power BI Import mode over views; KPI definitions stay in Sourcing | None | Accurate; first implementation status note added |
| ADR-012 — Infrastructure by Evidence | No new dependency or service; same PostgreSQL instance; text-based Power BI assets; no Premium/Embedded, warehouse, broker, or object storage | None | Accurate; M3 status note added |

ADR-001 and ADR-007 were reviewed for completeness and remain accurate; neither needed an M3 note because M3 introduced no deployment-topology or module-contract change.

No unrecorded architectural deviation exists. **No new ADR is proposed:** no qualification evidence forced an external analytical engine, incremental CDC pipeline, or DirectQuery topology change, which are the documented triggers in `implementation_plan.md` §8.4.

---

## 5. Post-Implementation Review

All 18 areas in `implementation_plan.md` §8.2 are complete with evidence references.

| # | Area | Result |
|---|---|---|
| 1 | Core vs. Sourcing boundary | Satisfied |
| 2 | Curated input evolution | Satisfied |
| 3 | Applicable SLA governance | Satisfied |
| 4 | KPI determinism and catalog | Satisfied — OD-03 approved |
| 5 | Eligibility, currency, grain | Satisfied |
| 6 | `analytics_sourcing` schema and lineage | Satisfied |
| 7 | Refresh budget qualification | Satisfied — gate confirmed; 60 s target missed (F-02) |
| 8 | BI read-only isolation | Satisfied |
| 9 | Async reporting and snapshots | Satisfied |
| 10 | Report idempotency and revisions | Satisfied |
| 11 | Operational risk boundary | Satisfied |
| 12 | Power BI contract and refresh policy | Satisfied — D06.1 confirmed |
| 13 | BI and reporting API | Satisfied |
| 14 | Permissions and draft isolation | Satisfied |
| 15 | Ground-truth reconciliation | Satisfied |
| 16 | Failure and retry resilience | Satisfied |
| 17 | Quality gates | Satisfied — §9 |
| 18 | Scope discipline | Satisfied — §8 |

---

## 6. M3 exit criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | KPIs calculated consistently and deterministically from validated data under documented, versioned formulas | **Verified** | `KPI_CATALOG_VERSION 1.0.0`; KPI suites; Stage 7 oracle equality over six months plus CUMULATIVE |
| 2 | Supplier and operational performance analyzable through `analytics_sourcing` via least-privilege read-only access and the versioned Power BI model | **Verified** | BI-role isolation suite; Power BI contract tests; D06.1 record |
| 3 | Requisition, PO, and delivery indicators accessible through the analytical layer and the Sourcing API | **Verified** | Fact views, tracking KPIs, nine routes, Stage 7 API equality |
| 4 | OTD strictly against committed dates; SLA strictly where applicable, `NOT_APPLICABLE` otherwise | **Verified** | Derived fact fields; empty-catalog `NOT_APPLICABLE` with zero denominator |
| 5 | Snapshots and reports retain period, `data_cutoff_at`, catalog versions, and evidence references | **Verified** | `refresh_runs` lineage, `v_data_freshness`, report evidence references |
| 6 | Business stakeholders validate KPI definitions, applicable SLA rules, and initial reporting/dashboard outputs | **Verified** | OD-03 (2026-11-28), D06.1 (2026-12-12), Stage 7 acceptance; owner sign-off 2026-12-12 |

---

## 7. Findings and residual risks

The full register is `implementation_plan.md` §8.3 (F-01–F-11). Summary:

| Reference | Finding | Severity | Disposition |
|---|---|---|---|
| F-01 | `purchase_order.requisition_no` missing from `validation.yaml`, making `QUOTE_TO_PO_PRICE_VARIANCE` unreachable | Medium | **Resolved** in Stage 7 (`9ce1af3`) with oracle regression |
| F-02 | D04.1 misses the aspirational 60 s target (71.4 s) while passing budget and read target | Low | Accepted; reopen condition not met |
| F-03 | Report-page pixels not captured; model-side D06.1 only | Low | Accepted; visual pass is a follow-up |
| F-04 | Desktop save converts PBIR to PBIR-Legacy and drops authored pages | Medium | Accepted with procedural control (never commit a Desktop save) |
| F-05 | `AMBIGUOUS` curated link unreachable while duplicates merge during promotion | Low | Accepted and documented; count remains exposed |
| F-06 | BI isolation proven under `SET ROLE`, not socket login | Low | Accepted; identical role, grants, and denial set |
| F-07 | XLSX quote emitter not ingested in acceptance | Low | Accepted; round-trip parse and M2 ingestion coverage |
| F-08 | Evidence filename variance vs the §8 checklist | Info | Accepted; index in §2 |
| F-09 | Synthetic dataset and local PostgreSQL, not production | Info | Accepted; reference-MVP evidence |
| F-10 | `Calendar` coverage derives from fact-view range | Low | Accepted; only calculated table, asserted |
| F-11 | No Power BI service refresh schedule | Info | Deferred to deployment |

No unresolved critical or high finding remains.

---

## 8. Scope and dependency audit

- `pyproject.toml` dependencies are unchanged since M2 sign-off (`git diff b5f6483..HEAD -- pyproject.toml` shows only pytest marker configuration).
- No ML/DVC/MLflow, LLM execution, n8n workflow, PDF/DOCX engine, object storage, message broker, warehouse, or Kubernetes capability exists.
- No exception, alert, approval, or remediation table exists; revisions stop at `0008_report_validation_correlation`.
- No API route, permission, or manifest field exists outside SDD `005`; Power BI carries no KPI definitions.
- Stage 8 changed documentation only.

---

## 9. Quality gates (fresh run, 2026-12-12)

| Gate | Command | Result |
|---|---|---|
| Lock integrity | `uv lock --check` | PASS — 139 packages resolved |
| Format | `uv run ruff format --check .` | PASS — 401 files already formatted |
| Lint | `uv run ruff check .` | PASS — all checks passed |
| Types | `uv run mypy src tests` | PASS — no issues in 271 source files |
| Full suite | `$env:BOPF_TEST_DATABASE_URL=...; uv run pytest -q` | PASS — 1137 passed, 1 deselected, 53 warnings in 218.37 s; coverage 93.75% against the 70% floor |

### Review scope

No adversarial review was run for Stage 8. This stage changes governance documentation only — no code, schema, configuration, security boundary, or executable behavior. The gate is completed by the reconciliation above plus explicit owner sign-off, per the selective-review policy in `AGENTS.md` §5.

---

## 10. Gate assessment and sign-off

| Hard gate (`execution_plan.md` Stage 8) | Status | Evidence |
|---|---|---|
| All six exit criteria have reproducible evidence | **Satisfied** | §6 |
| All 18 PIR items satisfied or explicitly dispositioned | **Satisfied** | §5; `implementation_plan.md` §8.2–§8.3 |
| ADRs reconciled; no undocumented deviation | **Satisfied** | §4; `system_design.md` M3 notes |
| Phase status updated | **Satisfied** | `execution_plan.md` §9, `implementation_plan.md` §9–§10, `README.md`. The roadmap tracks milestones only and has no per-milestone status field (M2 sign-off precedent left it unchanged), so no roadmap edit was made; completion is recorded in the phase documents. |
| System in a known state for the next phase | **Satisfied** | §8; clean working tree apart from this documentation change |
| Explicit project-owner sign-off recorded | **Satisfied** | Owner sign-off 2026-12-12, below |

**Stage 8 result: PASSED.**

**Sign-off record:** the project owner explicitly signed off **M3 — Business Intelligence** on 2026-12-12, confirming the verified exit criteria in §6, the qualification gates in `implementation_plan.md` §10.2, and accepting the residual risks in §7. M4/M5 entry readiness is recorded in `implementation_plan.md` §10.6; this sign-off authorizes neither M4 nor M5.

---

## 11. Post-sign-off actions

1. Update `execution_plan.md` §9 and the §8 checklist. **Done 2026-12-12.**
2. Update `implementation_plan.md` §9–§10 and the phase README status. **Done 2026-12-12.**
3. Commit the Stage 8 documentation and push only under explicit, operation-scoped authorization.
