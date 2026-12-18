# Phase Implementation Plan & Decisions
## M4 — Predictive Analytics & Anomaly Detection
### Business Operations Platform Foundation (BOPF) · Sourcing Operations Intelligence

| Property | Value |
|---|---|
| Document type | Phase Implementation Plan & Decisions |
| Phase | M4 — Predictive Analytics & Anomaly Detection |
| Version | 1.0 — M4 signed off 2026-12-18 |
| Status | Complete — Stages 0–7 passed; all six phase exit criteria evidenced; project-owner sign-off recorded |
| Preceding phase | M3 — Business Intelligence (signed off 2026-12-12) |
| Governing requirements | PRD §8 · Roadmap §3 M4 · Product Charter §10 · `invariants.md` |
| Authoritative ADRs | ADR-009 · ADR-012 · ADR-014 |
| Phase exit authority | Human Project Owner |

---

## 1. Phase Context

### Objective

Determine which anomaly-detection use cases have sufficient data, a working deterministic baseline, and a justified ML model. Deliver only what that evidence supports.

The phase has an explicit gate: if the data is insufficient or no ML model demonstrates measurable improvement over its deterministic baseline, the phase closes with deterministic baselines as the operational output. That is a valid and acceptable outcome.

### Applicable requirements and invariants

| Requirement / Invariant | Source | Relevance |
|---|---|---|
| ML introduction gate: 12-month history, deterministic baseline established, model demonstrates measurable improvement | PRD §8.4 | Governs whether any ML model ships |
| Anomaly detection: price deviation, lead-time deviation, response-time deviation | Roadmap M4 · PRD MVP-12 | Defines the candidate use cases |
| ML outputs are probabilistic signals, not authoritative decisions | PRD §8.1 · ADR-009 | Governs how ML results are used |
| Evaluation uses a documented dataset with known / labeled anomalies | Product Charter §8-D | Required for quality evidence |
| Infrastructure by evidence — ML tools introduced only when predictive modeling is a concrete requirement | ADR-012 · ADR-014 | Governs whether DVC / MLflow are introduced this phase |
| Anomaly predictions cannot directly trigger high-impact business decisions without validation | Product Charter §8-D | ML outputs surface for human review only |
| Business modules own their domain logic; Platform Core must not own business-specific logic | INV-003 | Anomaly logic and schema belong in Sourcing, not Platform Core |
| Authoritative KPI calculations, matching, thresholds, permissions, and policy enforcement must be deterministic; LLM/ML output must not independently establish these | INV-010 | Deterministic baselines are mandatory; ML provides a probabilistic signal only |
| AI/ML outputs must operate within explicit task, input, output, and authority boundaries; output must be validated before use | INV-011 | ML anomaly results require explicit contracts and validation before surfacing |
| Consequential actions require the appropriate human authority; AI-assisted outputs must not bypass required review | INV-012 | Anomaly signals surface for human review; they cannot trigger consequential actions autonomously |
| Long-running operations must be executed outside the synchronous API request lifecycle through the job execution mechanism | INV-008 | Anomaly detection runs as a worker handler; it must not execute inline in API requests |
| Retryable operations must tolerate duplicate execution | INV-009 | Anomaly detection jobs must be idempotent |
| New infrastructure expands only with evidence and proportionate justification | INV-017 | Governs DVC and MLflow introduction; both require concrete justification |
| PostgreSQL is the authoritative structured application store; analytical read models must not become alternative sources of truth | INV-006 | Anomaly results persist in `sourcing` schema; `analytics_sourcing` view is read-only derived |
| Consequential operations must be traceable | INV-014 | Anomaly detection jobs must carry correlation IDs; results must reference source entities |

### Entry conditions (all satisfied at M3 sign-off 2026-12-12)

- `analytics_sourcing` schema realized: 10 tables, 10+ views, full-snapshot refresh.
- 14 KPI codes deterministic under `KPI_CATALOG_VERSION 1.0.0`.
- Delivery OTD, lead time, SLA compliance, and quote-to-PO price variance are calculated and exposed.
- Worker execution model proven reliable through three milestones of fault-and-retry falsification.
- Sourcing curated entity tables realized: supplier, requisition, quote, purchase order, delivery.

### Phase exit criteria

1. Deterministic anomaly baselines are implemented and tested for the accepted use cases.
2. Historical data suitability is assessed and documented per use case.
3. Candidate ML models, where justified, are evaluated against their deterministic baselines.
4. Model performance and limitations are documented with appropriate metrics.
5. Only models with demonstrated measurable improvement are considered for integration.
6. Use cases that do not satisfy data or performance requirements remain deterministic.

### Dependencies on subsequent phases

M5 (AI Intelligence) may consume anomaly signals as context for report narrative generation. Any anomaly result persisted in this phase must carry a schema-stable representation usable by M5 without coupling to ML internals.

---

## 2. Current State Audit

### What exists

**Analytical read models (realized, M3).**
`analytics_sourcing` holds: `supplier_performance_by_period`, `delivery_facts`, `quote_facts`, `po_facts`, `requisition_facts`, `period_aggregates`, `sla_compliance_summary`, `risk_summary`, `refresh_runs`, and `v_data_freshness`, plus eleven views. All tables are populated by `sourcing.analytics_refresh` running in the independent worker.

**KPI engine (realized, M3).**
`modules/sourcing/kpi/`: closed `KPI_CATALOG_VERSION 1.0.0` with 14 codes. Delivery delay days (`AVG_DELIVERY_DELAY_DAYS`, `LATE_DELIVERY_COUNT`), quote response days (`AVG_QUOTE_RESPONSE_DAYS`), and quote-to-PO price variance (`QUOTE_TO_PO_PRICE_VARIANCE`) are already computed deterministically.

**Risk indicators (realized, M3).**
`modules/sourcing/kpi/risk.py` assembles 7 read-only operational risk indicators from curated rows (late delivery count, overdue PO count, SLA breach count, and derived severity signals). These are already exposed through the reporting routes.

**Sourcing curated entities (realized, M2).**
5 curated entity tables in the `sourcing` schema: suppliers, requisitions, quotes, purchase orders, deliveries — with normalized dates, Decimal amounts, ISO currencies, fingerprints, and reconciliation state.

**Validation catalog (realized, M2).**
`RULESET_VERSION 1.0.0`, 28 rules. Deterministic. No ML or fuzzy matching.

**Worker execution (realized, M1–M3).**
`FOR UPDATE SKIP LOCKED`, bounded retries, sweeper. Handler registration pattern established.

**Evaluation scaffolding (present, empty).**
`evaluation/ml/` and `evaluation/llm/` exist as `.gitkeep` placeholders. No datasets, no pipelines, no model code.

**DVC scaffolding (present, empty).**
`dvc.yaml` (empty except a comment), `params.yaml` (empty). DVC is not initialized (`dvc init` not run). No `.dvc/` directory.

**Data directory (present, sparse).**
`data/sourcing/landing/` exists and is empty. `data/synthetic/` has a `.gitkeep`. No actual datasets are present in the repository.

### What is missing

| Gap | Significance for M4 |
|---|---|
| No real or synthetic historical dataset with 12 months of delivery history | The ML introduction gate cannot be evaluated until this exists |
| No labeled anomaly dataset | Required for precision/recall evaluation of any candidate ML model |
| No deterministic anomaly baseline implementation | Required before any ML comparison is valid |
| No anomaly result persistence (table or schema) | Required before ML outputs can surface in operational workflows |
| No ML model code, feature engineering, or training pipeline | Expected gap; to be introduced only after data suitability is confirmed |
| DVC not initialized | Only relevant if ML modeling is confirmed; not a prerequisite |
| No `sourcing.anomalies` or `analytics_sourcing.anomaly_*` table | ML outputs have no place to land |
| No M5-ready anomaly signal schema | Needed to avoid coupling M5 to ML internals |

### Latent risks

**Data sufficiency.** The synthetic dataset in `data/` is empty. M4 cannot proceed to ML evaluation without a representative historical dataset. The phase must provision this before any modeling work.

**Baseline adequacy.** The KPI engine already computes delivery delay and price variance deterministically, but it does not classify individual deliveries or quotes as anomalous against a statistical threshold. Anomaly classification is a distinct capability from KPI aggregation.

**Result ownership.** Anomaly signals are domain-specific Sourcing output. They must live in `modules/sourcing/`, not in Platform Core (INV-003). The persistence table belongs in the `sourcing` schema, not `analytics_sourcing` (INV-006).

---

## 3. Phase Scope and Requirement Assessment

### Scope

M4 delivers anomaly detection for three candidate use cases: price deviation, delivery lead-time deviation, and supplier response-time deviation. Each use case follows the same progression:

1. Assess data suitability.
2. Implement a deterministic baseline.
3. If the data gate and baseline are established, evaluate an ML candidate.
4. Persist anomaly results in a stable schema.
5. Expose anomaly signals through the existing API and worker pattern.

The phase does not implement: n8n notifications triggered by anomalies, exception-workflow tables, human approval flows for anomaly-originated exceptions, or LLM narrative generation (M5). It does not implement production deployment of ML models in an inference service.

### Requirement tensions

**Tension 1: ML gate vs. delivery pressure.**
The PRD requires a deterministic baseline before ML introduction, and 12 months of historical data as the working threshold. With no real data in the repository, the phase must generate a credible synthetic dataset and document its limitations. This is a constraint, not a blocker — the roadmap explicitly accepts deterministic output as a valid phase result.

**Tension 2: DVC introduction timing.**
ADR-014 defers DVC until predictive modeling is a concrete requirement. M4 is the first phase where it becomes concrete *if* modeling proceeds. The decision of whether to introduce DVC during M4 (versus deferring reproducibility tooling until M5 or beyond) is one of the material decisions below.

**Tension 3: Anomaly result schema stability.**
M5 may consume anomaly signals. If the anomaly result table is defined solely around ML output (score, model version), it becomes unstable when the model changes. If it is defined as a business-level signal (deviation category, severity, evidence reference), it is stable regardless of the underlying detection method. This is a schema design decision.

**Tension 4: Anomaly detection vs. exception management.**
The PRD defines an exception catalog (FR-EXC-01–08) with status, severity, investigation ownership, and human escalation. M4 produces anomaly *signals*. Converting a signal into an exception with its full workflow lifecycle is M6 scope. This phase must not silently introduce exception-workflow tables that belong to M6.

### Assumptions

- The reference MVP uses synthetic data. The 12-month threshold is applied to the synthetic dataset with explicit documentation of that limitation.
- Anomaly signals produced by this phase surface for human review through the existing analytical reporting layer, not through a new exception workflow.
- If no ML model clears the baseline on the synthetic data, the phase closes with deterministic baselines as the operational output.

---

## 4. Candidate Feature Register

| Candidate ID | Candidate feature | Requirement / need | Decisions | Dependencies | Disposition | SDD depth |
|---|---|---|---|---|---|---|
| `001-data-foundation` | Historical synthetic dataset and data suitability assessment | PRD §8.4 ML gate · Roadmap M4 "sufficient historical data" exit criterion | D-01 | M2 curated entities | **Accepted** | Light spec: dataset schema, volume, labeling strategy, documentation format |
| `002-deterministic-baselines` | Deterministic anomaly baselines for price deviation, lead-time deviation, and response-time deviation | PRD MVP-12 · Roadmap M4 · ADR-009 | D-02 | `001-data-foundation` · KPI engine (M3) | **Accepted** | Spec required: threshold rules, baseline algorithm, classification output |
| `003-anomaly-persistence` | Anomaly result schema in `sourcing` schema; M5-compatible signal representation | PRD FR-EXC-02 · Roadmap M4 "signals integrated into operational monitoring" | D-03 | `002-deterministic-baselines` | **Accepted** | Spec required: table definition, signal envelope, stability contract |
| `004-ml-evaluation` | ML candidate model(s) evaluated against deterministic baselines; deployment decision gated | PRD §8.4 · Roadmap M4 "ML model development where justified" | D-04 · D-05 | `001-data-foundation` · `002-deterministic-baselines` | **Accepted — conditional** (proceeds only if data gate passes) | Spec required only after D-04 and D-05 decisions are approved |
| `005-ml-reproducibility` | DVC and MLflow introduction for pipeline and experiment reproducibility | ADR-014 · Roadmap M4 · PRD §8.4 | D-06 | `004-ml-evaluation` | **Accepted — conditional** (proceeds only if `004` proceeds) | Light spec: DVC initialization, remote convention, MLflow tracking setup |
| `006-anomaly-api-surface` | Anomaly signals surfaced through existing API pattern and analytical views | Roadmap M4 "signals integrated into operational monitoring" | D-03 | `003-anomaly-persistence` | **Accepted — SDD closed; folded into `003` SDD** (covered by approved `003` FR-AP-05/06/21–24; AC-03, AC-12–13; no separate spec) | Folded into `003` SDD; no separate spec needed |

**Candidate `004` and `005` are contingent on D-04 approval (data gate confirmed) and D-05 approval (ML model demonstrates measurable improvement). If either gate fails, `002` and `003` constitute the full phase output.**

---

## 5. Decision Log Summary

| ID | Title | Approval required | Status |
|---|---|---|---|
| D-01 | Synthetic dataset strategy and data suitability assessment method | Yes | Approved — Batch 1 |
| D-02 | Deterministic baseline algorithm and classification threshold governance | Yes | Approved — Batch 1 |
| D-03 | Anomaly result schema design and M5 stability contract | Yes | Approved — Batch 1 |
| D-04 | ML introduction gate: data sufficiency confirmation | Yes — conditional gate | Approved — Batch 2 |
| D-05 | ML model selection and baseline improvement threshold | Yes — conditional on D-04 | Approved — Batch 3 |
| D-06 | DVC and MLflow introduction scope and boundaries | Yes — conditional on D-05 | Approved — Batch 3 |

### Recommended approval order

| Batch | Decisions | Status / Reason |
|---|---|---|
| **Batch 1** | D-01, D-02, D-03 | Approved — these are independent of whether ML proceeds; they determine the guaranteed phase output and must be approved before any implementation begins |
| **Batch 2** | D-04 | Approved — gate criteria and per-use-case assessment procedure approved; gates whether ML work begins and depends on D-01 producing an assessment. The per-use-case proceed decision remains pending that assessment |
| **Batch 3** | D-05, D-06 | Approved — depend on D-04 confirmation; approved together since D-06 is contingent on D-05. Activation of either remains conditional on the D-04 gate outcome per use case |

---

## 6. Decisions

---

### D-01 — Synthetic Dataset Strategy and Data Suitability Assessment

> **✅ APPROVED — Batch 1**
> Option A is approved. Rejected alternatives and trade-offs are retained below for traceability and must not be treated as the approved implementation constraint.

#### Question

What historical dataset does M4 use, and how is data suitability for the three candidate use cases assessed and documented?

#### Context

No real or synthetic historical dataset with 12 months of delivery history exists in the repository. `data/sourcing/landing/` and `data/synthetic/` are empty. The ML introduction gate in the PRD requires documented data suitability — not just volume, but quality and representativeness for each proposed modeling task.

The evaluation scaffolding at `evaluation/ml/` exists as a placeholder but is empty. The ingestion pipeline (M2) is already capable of ingesting CSV/XLSX data into the `sourcing` curated entity tables, so the question is not how to build an ingestion pipeline but what data to generate and how to document its limitations.

#### Governing requirements / invariants

- PRD §8.4: 12 months of relevant delivery history per supplier or category, plus documented data quality assessment, before ML is introduced.
- PRD NFR-DAT-05: synthetic datasets must be clearly distinguishable from real business data.
- Roadmap M4 exit criterion: "Historical data suitability has been assessed and documented."
- Product Charter §8-D: evaluation dataset must contain known or labeled anomalies.
- INV-010: authoritative calculations remain deterministic; the dataset enables ML evaluation, not ML authority.
- INV-014: synthetic data records must carry source identifiers sufficient to trace them through the platform (ingestion ID, batch reference, source label).

#### Options

**Option A: Generate synthetic data programmatically and document limitations explicitly.**
Write a dataset generator (`data/synthetic/generator.py` or similar) that produces 18 months of sourcing history (suppliers, purchase orders, deliveries, quotes) with injected labeled anomalies at known positions and rates. Document the generation parameters, limitations, and the gap from real operational data.

**Option B: Use the existing M2 sample data only.**
The repository has sample data intended for ingestion testing. If that data covers 12+ months and has labeled anomalies, it may be sufficient. If not, this option is unavailable.

**Option C: Defer M4 until real data is available.**
Closes the phase as "data insufficient" without any ML or baseline work.

#### Trade-offs

Option B is eliminated by audit: `data/sourcing/landing/` is empty. Option C is a valid outcome per roadmap design but forfeits the opportunity to establish and test the detection infrastructure against synthetic data, which has its own value for the M5 AI pipeline. Option A produces a known-gap dataset that enables the full detection pipeline while being clearly labeled as synthetic reference data.

#### Recommendation

**Option A.** Generate a synthetic 18-month dataset with injected anomalies at documented positions, rates, and severities. Document generation parameters in a `README` alongside the data. The dataset must be distinguishable from real data at every layer. Its limitations (no seasonal variation, no real supplier behavior, simplified price distributions) must be recorded and carried into the M4 evaluation report.

The dataset generator lives in `data/synthetic/`. It uses the existing connector infrastructure (CSV ingest) to load data into the `sourcing` curated tables. It does not introduce a new ingestion pathway.

#### Approval required

Yes. The dataset design — volume, supplier count, injection rate, anomaly categories — determines whether the ML gate can be evaluated fairly. Human approval is required before data generation begins.

#### Decision status

**Approved — Batch 1.** Option A (programmatic synthetic data generation with explicit limitations documentation) is approved and becomes the implementation constraint for `001-data-foundation`.

#### Consequences

- A synthetic dataset generator is added to `data/synthetic/`.
- The dataset is ingested through the existing M2 CSV connector and worker pipeline.
- A data suitability assessment document is produced as part of `001-data-foundation` SDD, covering each of the three candidate use cases. (Corrected 2026-12-14: the assessment must precede the D-04 gate, so it cannot be produced inside the gated `004` package.)
- All synthetic data is labeled with a distinguishing source identifier (e.g., `SOURCE_ID = "synthetic-m4-reference"`).
- The dataset is not committed to Git if it is large; a DVC pointer is used only if D-06 is approved. Otherwise, generation parameters and instructions are committed; the generated files are gitignored.

---

### D-02 — Deterministic Baseline Algorithm and Threshold Governance

> **✅ APPROVED — Batch 1**
> Option A (including nested sub-decision D-02.1) is approved. Rejected alternatives and trade-offs are retained below for traceability and must not be treated as the approved implementation constraint.

#### Question

What algorithm governs each deterministic anomaly baseline, and who owns the classification thresholds?

#### Context

Three candidate use cases: price deviation, delivery lead-time deviation, and supplier response-time deviation. The KPI engine already computes aggregated KPIs for all three (QUOTE_TO_PO_PRICE_VARIANCE, AVG_DELIVERY_DELAY_DAYS, AVG_QUOTE_RESPONSE_DAYS), but it does not classify individual events as anomalous. An anomaly baseline must classify individual deliveries, quotes, or orders against a threshold derived from historical behavior.

Thresholds could be: fixed (e.g., >20% price deviation), statistics-based (e.g., >2 standard deviations from supplier's 12-month mean), or configurable (externally supplied, like SLA rules).

This decision also governs threshold ownership: if thresholds are fixed in code, they require a code change to adjust. If they are configurable (like SLAs), a business owner can change them without a deployment.

#### Governing requirements / invariants

- ADR-009: authoritative anomaly classification is deterministic code, not ML or prompt output.
- PRD FR-EXC-04: exception thresholds must be configurable or explicitly documented, with authorized ownership.
- PRD §7.5: KPI calculations, price and quantity comparisons, and exception threshold evaluation are deterministic.
- M3 precedent: SLA rules are configuration (`config/slas.py`), not hardcoded.
- INV-010: authoritative anomaly classification is a business rule; it must be deterministic, testable, and traceable to explicit inputs.
- INV-003: threshold governance belongs in the Sourcing module; Platform Core must not own or define anomaly thresholds.

#### Options

**Option A: Statistics-based rolling baseline, configurable multiplier.**
For each supplier (or category where data is thin), compute the mean and standard deviation of the relevant metric over the trailing 12 months. A data point is classified as anomalous if it deviates by more than N standard deviations. N is a configurable multiplier (defaulting to, e.g., 2.5), stored in a YAML catalog following the M3 SLA catalog pattern.

**Option B: Fixed percentage threshold, hardcoded per use case.**
Define category-specific thresholds as constants (e.g., 20% price deviation, 5-day lead-time overrun). No runtime configurability. Changes require code review.

**Option C: Percentile-based, configurable percentile cutoff.**
Classify a data point as anomalous if it falls beyond the Nth percentile of the supplier's historical distribution. Percentile is configurable.

#### Trade-offs

Option B is the simplest but hardcodes business judgment into source code, which contradicts PRD FR-EXC-04 and the M3 SLA precedent. It also cannot adapt to suppliers with different scale (a 20% deviation for a small supplier may be normal for a large one).

Option A and C are both reasonable and both configurable. Option A (standard deviations) requires at least ~20 data points per supplier/metric to be statistically meaningful and degrades gracefully by falling back to a global category baseline when supplier history is thin. Option C (percentiles) is more robust to non-normal distributions but provides less intuitive threshold expressions for business owners.

The principal risk with any statistics-based approach: the first time a genuinely anomalous period contributes to the baseline, the baseline shifts. Baselines should be computed over a rolling historical window that excludes the classification period.

#### Recommendation

**Option A** with one sub-decision on baseline scope (see D-02.1 below). The rolling-window statistics approach is consistent with the M3 SLA catalog pattern, respects configurable thresholds, and is independently testable as pure functions — consistent with the testing principle already applied to the KPI engine.

**Configuration format:** a YAML catalog at `config/anomaly_thresholds.yaml` (analogous to SLA rules) with entries per use case, supplying the multiplier, minimum sample threshold, and fallback behavior.

#### Approval required

Yes. Threshold governance — specifically whether thresholds are configurable external config vs. code constants — is a business data ownership decision that affects who can change them and how.

#### Decision status

**Approved — Batch 1.** Option A with nested sub-decision D-02.1 (statistics-based rolling baseline with configurable multiplier, YAML catalog at `config/anomaly_thresholds.yaml`, per-supplier with category fallback) is approved and becomes the implementation constraint for `002-deterministic-baselines`.

#### Nested decision D-02.1 — Baseline scope: per-supplier vs. per-category fallback

**Question.** When a supplier has fewer than the minimum sample count, should the baseline fall back to a category-level mean/SD, a global mean/SD, or abstain?

**Governing constraints.** Per D-01, the synthetic dataset will have multiple suppliers. Some may have thin history by design. ADR-009 and INV-010: an anomaly classification that cannot be computed deterministically must abstain rather than produce an unsupported result.

**Recommendation.** Fall back to category-level mean/SD if the supplier count is below the minimum threshold (e.g., 20 data points). If the category is also thin, classify as `INSUFFICIENT_DATA` rather than inventing a signal. This is the same conservative approach used for SLA compliance where no applicable SLA exists.

**Approval:** inherits D-02 approval. No separate approval required unless the fallback strategy is disputed.

**Consequences.** The baseline engine must expose the classification basis (supplier, category, or insufficient data) as part of the anomaly result, so downstream consumers know the confidence of the signal. This is recorded in D-03.

---

### D-03 — Anomaly Result Schema Design and M5 Stability Contract

> **✅ APPROVED — Batch 1**
> Option A is approved. Rejected alternatives and trade-offs are retained below for traceability and must not be treated as the approved implementation constraint.

#### Question

What is the schema of an anomaly result, and how is it designed to remain stable across detection method changes (deterministic vs. ML)?

#### Context

Anomaly signals must land somewhere — a table in the `sourcing` schema is the natural place, owned by the Sourcing module. M5 may consume these signals as context for narrative generation and report content. If the schema is tightly coupled to ML internals (model version, raw score), it becomes unstable when the detection method changes. If it is expressed as a business-level signal (deviation category, severity, evidence), it is stable regardless of whether the underlying detection is deterministic or ML-based.

The existing `kpi/risk.py` assembles 7 risk indicators but does not classify individual events as anomalous or persist them as addressable records. The `analytics_sourcing.risk_summary` view holds aggregate counts, not individual anomaly records.

This schema must also not introduce exception-workflow columns (status, assignment, resolution) that belong to M6.

#### Governing requirements / invariants

- PRD FR-EXC-02: each detected exception must have a category and supporting evidence.
- PRD FR-EXC-03: exceptions must have a defined status and severity.
- Roadmap M4 scope: signals integrated into operational monitoring — not full exception workflow.
- ADR-002: Sourcing owns its domain entities; `sourcing` schema is the right location.
- M5 dependency: anomaly records must carry enough business context for narrative generation without exposing ML internals.
- INV-003: anomaly schema and logic reside in Sourcing; no anomaly columns belong in Platform Core tables.
- INV-006: `sourcing.anomaly_signals` is the authoritative store; `analytics_sourcing.v_anomaly_signals` is a derived read-only view and must not become an independent source of truth.
- INV-012: the schema must not introduce exception-workflow columns (status, assignee, resolution) that would permit automated consequential actions; those belong to M6.
- INV-014: each signal must carry `signal_id`, `detected_at`, entity reference, and `detection_method`/`detection_version` to support traceability across the job execution and downstream consumption.

#### Options

**Option A: Business-level signal schema.**
Table `sourcing.anomaly_signals` with: `signal_id`, `use_case` (price_deviation, lead_time, response_time), `entity_type` (delivery, quote, purchase_order), `entity_id`, `supplier_id`, `detection_period`, `detected_at`, `classification` (ANOMALY, NORMAL, INSUFFICIENT_DATA), `severity` (HIGH, MEDIUM, LOW, NONE), `deviation_value`, `baseline_value`, `baseline_basis` (supplier, category, global), `detection_method` (deterministic, ml_isolation_forest, etc.), `detection_version`, `evidence` (JSONB), `suppressed` (bool).

**Option B: ML-centric schema.**
Include raw model score, feature vector reference, model artifact hash. Business classification derived at query time.

#### Trade-offs

Option B couples consumers to the ML execution context. Changing the model requires schema migration or view redefinition. Option A expresses the result as a business signal; the detection method is recorded for traceability but is not part of the primary identity or query contract.

Option A's `detection_method` and `detection_version` fields make the production history auditable without coupling the downstream query contract to model internals.

#### Recommendation

**Option A.** The business-level signal schema. `sourcing.anomaly_signals` is the new migration target. No exception-workflow columns (no status, assignee, resolution — those are M6).

The schema is introduced in migration `0009_sourcing_anomaly_signals`.

Anomaly signals are exposed through a new view in `analytics_sourcing` (`v_anomaly_signals`) readable by `bopf_bi_reader`, consistent with the existing BI access pattern.

A new API route `GET /api/v1/sourcing/anomaly-signals` returns paginated signals with filtering by use case, supplier, severity, and period. It follows the existing entity route pattern and requires `sourcing.read`.

#### Approval required

Yes. The schema is a new persistence contract that M5 will depend on. Schema stability once M5 is in scope requires human authorization of the design before implementation.

#### Decision status

**Approved — Batch 1.** Option A (business-level signal schema in `sourcing.anomaly_signals`, migration `0009_sourcing_anomaly_signals`, `analytics_sourcing.v_anomaly_signals` read-only view, `GET /api/v1/sourcing/anomaly-signals` API) is approved and becomes the implementation constraint for `003-anomaly-persistence`.

---

### D-04 — ML Introduction Gate: Data Sufficiency Confirmation

> **✅ APPROVED — Batch 2**
> The gate criteria and per-use-case assessment procedure are approved. This does not pre-approve ML introduction for any use case: the proceed / proceed-for-subset / do-not-proceed outcome still requires the suitability assessment produced under D-01, reviewed per use case. All three gate outcomes below are retained for traceability.

#### Question

After the synthetic dataset is produced and the data suitability assessment is complete, is the data sufficient to proceed with ML model development for one or more of the three use cases?

#### Context

This is a conditional gate decision. It cannot be answered before D-01 and D-02 are implemented and the suitability assessment is produced. It is recorded here to make the gate explicit and to prevent ML work from beginning without approval.

The gate criteria are defined by the PRD and roadmap: 12-month history, documented data quality, a working deterministic baseline established, and the data must be suitable for the proposed modeling task (not just voluminous).

#### Governing requirements / invariants

- PRD §8.4: 12-month threshold, plus quality assessment and documented limitations.
- Roadmap M4: "Only models demonstrating measurable improvement are considered for operational use."
- ADR-012: infrastructure introduced only by evidence.
- INV-017: ML model introduction is new infrastructure with operational risk; it requires a documented requirement and proportionate justification — which is what this gate provides.
- INV-010: the gate exists to ensure ML supplements deterministic baselines rather than replacing them without demonstrated improvement.

#### Options

This decision does not have design alternatives. It has three outcomes:

- **Proceed for all three use cases:** all three pass the gate.
- **Proceed for a subset:** one or two use cases pass; the remainder stay deterministic.
- **Do not proceed:** no use case passes; phase closes with deterministic baselines.

#### Recommendation

Evaluate each use case independently. For each, the suitability assessment must answer:

1. How many supplier × period data points exist?
2. What is the missing-data rate for the key fields?
3. Is there sufficient variance to distinguish anomalous from normal?
4. Is the labeled anomaly rate sufficient for precision/recall evaluation (at least 5–10% of records)?

The assessment document is the approval artifact for this gate. Human Project Owner reviews it and approves, partially approves, or rejects ML introduction per use case.

#### Approval required

Yes — this is an explicit gate. Human approval of the suitability assessment is required before any ML model code is written.

#### Decision status

**Approved — Batch 2.** The gate criteria (12-month history, documented data quality, working deterministic baseline, task suitability) and the per-use-case assessment procedure are approved. This approval does not authorize ML model code: `004-ml-evaluation` may proceed for a use case only after the D-01 suitability assessment is produced (with the D-02 deterministic baseline established) and that use case is approved on its own evidence.

---

### D-05 — ML Model Selection and Baseline Improvement Threshold

> **✅ APPROVED — Batch 3**
> Option A (Isolation Forest) and the baseline improvement threshold are approved. Rejected alternatives and trade-offs are retained below for traceability and must not be treated as the approved implementation constraint. Activation remains conditional on the D-04 gate outcome per use case.

#### Question

Which ML algorithm is appropriate for each approved use case, and what constitutes measurable improvement over the deterministic baseline?

#### Context

Conditional on D-04. The roadmap and product charter identify anomaly detection as the target capability. The charter explicitly names Isolation Forest as a candidate, with the caveat that the deterministic baseline must be evaluated first.

The model selection question is not purely a modeling choice — it also affects the testability, interpretability, and operational safety of the signal. A model whose classification cannot be explained in business terms is harder to surface for human review.

#### Governing requirements / invariants

- PRD §8.4: measurable improvement over deterministic baseline; evaluation results documented.
- Product Charter §8-D: "Anomaly Precision and Recall" as the evaluation metric.
- ADR-009: ML provides probabilistic signals, not authoritative decisions.
- PRD §8.1: AI outputs must not replace deterministic rules.
- INV-011: the ML model must operate within explicit task, input, output, and authority boundaries; its output must be validated (against schema and business rules) before it is treated as usable business information.
- INV-010: the improvement threshold is a business quality gate, not a purely technical benchmark; it determines whether a probabilistic model may supplement (never replace) the deterministic baseline.
- INV-012: ML anomaly signals must surface for human review; they must not autonomously trigger consequential actions regardless of model confidence.

#### Options

**Option A: Isolation Forest (Scikit-learn).**
Unsupervised anomaly detection. Appropriate when labeled training data is limited (semi-supervised setting). No ground truth required for training; the synthetic labeled dataset is used for evaluation only. Interpretable via feature contributions. Directly referenced in the product charter.

**Option B: Z-score / DBSCAN / Local Outlier Factor.**
Alternative unsupervised methods. Z-score is equivalent to the deterministic baseline in Option A of D-02 — there is no uplift from introducing it as "ML." DBSCAN and LOF may work but require more tuning and are harder to explain to business users.

**Option C: Supervised binary classifier (gradient boosting).**
Requires labeled training data. The synthetic dataset could be labeled, but training a supervised model on synthetic data and deploying it against real data would have high generalization risk. Not recommended as the primary approach.

#### Recommendation

**Option A, Isolation Forest**, as the first ML candidate. It is the simplest defensible choice, referenced in the charter, and interpretable. The improvement threshold is defined as:

- Precision ≥ deterministic baseline precision, AND
- Recall ≥ deterministic baseline recall, AND
- F1 improvement ≥ 5 percentage points on the labeled evaluation set.

If Isolation Forest does not clear the threshold, the use case stays deterministic. The result is documented as the evaluation output regardless of which way it goes.

Sub-decision D-05.1 (nested): model hyperparameter governance — whether `contamination` and `n_estimators` are fixed in `params.yaml` or resolved at training time from data statistics. This is an implementation detail determined by D-05 approval; no separate approval required.

#### Approval required

Yes. The improvement threshold (5 pp F1 uplift) is a business quality decision, not purely a modeling choice.

#### Decision status

**Approved — Batch 3.** Option A (Isolation Forest, Scikit-learn) and the improvement threshold (precision ≥ baseline precision, recall ≥ baseline recall, F1 improvement ≥ 5 percentage points on the labeled evaluation set) are approved, including nested sub-decision D-05.1 (hyperparameter governance in `params.yaml`; no separate approval required). This approval does not by itself activate ML work: `004-ml-evaluation` proceeds for a use case only if that use case passes the D-04 gate on its suitability assessment evidence, and the model must still clear the approved threshold against the deterministic baseline to be considered for operational use.

---

### D-06 — DVC and MLflow Introduction Scope and Boundaries

> **✅ APPROVED — Batch 3**
> Option B (MLflow only, DVC deferred) is approved. Rejected alternatives and trade-offs are retained below for traceability and must not be treated as the approved implementation constraint. Activation remains conditional on D-04 → D-05.

#### Question

Should DVC and MLflow be introduced in M4, and if so, what is their scope?

#### Context

Conditional on D-05 (ML model is approved for at least one use case). ADR-014 defers both tools until predictive modeling is a concrete requirement. M4 is the first phase where that requirement exists — if D-05 is approved. If D-05 is not approved, this decision is moot.

The core boundary question is what DVC owns versus what already exists: the ingestion pipeline (Git-tracked code, PostgreSQL data) must not migrate to DVC. DVC owns only the ML engineering artifacts: training snapshots, feature engineering outputs, pipeline definitions, and model artifacts.

#### Governing requirements / invariants

- ADR-014: DVC introduced when predictive modeling requires reproducibility; must not manage operational transactions.
- Blueprint §4: DVC versions datasets, pipeline definitions, model artifacts; it is an ML engineering tool, not a platform-wide data store.
- ADR-012: infrastructure by evidence.
- INV-017: DVC and MLflow are new infrastructure components; their introduction requires a documented requirement and proportionate justification.
- INV-003: DVC and MLflow are ML engineering tools scoped to the Sourcing ML pipeline; they must not impose dependencies on Platform Core or other modules.
- INV-006: DVC must not manage operational business records or curated entity tables; PostgreSQL remains the authoritative store for all application state.

#### Options

**Option A: Introduce DVC and MLflow in M4, scoped to ML pipeline only.**
`dvc init` in the repository. DVC remote configured to local path in development (S3 when production is set up). `dvc.yaml` defines `validate → features → train → evaluate` stages. MLflow experiment tracking for Isolation Forest runs. DVC and MLflow are `dev` dependencies, not API or worker dependencies.

**Option B: Introduce MLflow only (no DVC).**
MLflow for experiment tracking. Training data snapshots stored in `data/synthetic/` as Git-tracked files (acceptable for synthetic data at MVP scale). DVC deferred to production when datasets are large enough to require remote storage.

**Option C: Defer both tools; use plain Python scripts and Git.**
No DVC or MLflow. Training scripts, evaluation metrics, and model artifacts tracked in Git or generated on demand. Acceptable for a one-off synthetic evaluation.

#### Trade-offs

Option C is the minimum viable approach for a synthetic evaluation dataset. The risk is that it establishes a precedent of ad-hoc ML tracking that will need to be replaced when real data is introduced. Option A establishes the reproducibility infrastructure now; the cost is the DVC initialization and remote configuration. Option B is a reasonable middle ground.

For a synthetic-data phase with one candidate algorithm, the operational need for DVC remote storage is low. MLflow provides the experiment tracking that actually matters for the approval record (parameters, metrics, model artifact reference).

#### Recommendation

**Option B for M4.** Introduce MLflow for experiment tracking and model lifecycle. Defer DVC until real production data makes remote dataset versioning necessary. DVC scaffolding (`dvc.yaml`, `params.yaml`) is already present — populate `params.yaml` with model hyperparameters. If D-05 is approved for a second phase with real data, DVC initialization is a one-step addition (the scaffolding is in place). Record this as the accepted limitation in the Open Implementation Notes.

#### Approval required

Yes. This determines whether the DVC toolchain (ADR-014 trigger) is activated in M4 or deferred to production readiness.

#### Decision status

**Approved — Batch 3.** Option B (introduce MLflow for experiment tracking; defer DVC until real production data requires remote dataset versioning; populate `params.yaml` with model hyperparameters) is approved. Scope remains conditional: MLflow is introduced only if `004-ml-evaluation` is activated for at least one use case following a passed D-04 gate and an approved D-05 model; if no use case proceeds, `005-ml-reproducibility` does not activate.

---

## 7. What Happens After Approval

Once all Batch 1 decisions (D-01, D-02, D-03) are approved:

1. Approved decisions become implementation constraints for `001-data-foundation`, `002-deterministic-baselines`, and `003-anomaly-persistence`.
2. SDD specs for `001`, `002`, and `003` are drafted and submitted for approval.
3. Implementation of `001` begins. The data suitability assessment is produced as part of `001` completion.
4. The suitability assessment triggers Batch 2 (D-04).
5. D-04 outcome determines whether `004-ml-evaluation` and `005-ml-reproducibility` proceed.
6. If D-04 approves one or more use cases, Batch 3 decisions (D-05, D-06) are submitted.
7. D-05 and D-06 approval unlocks `004-ml-evaluation` and `005-ml-reproducibility`.
8. Any material deviation from an approved decision — including finding that the synthetic data is insufficient for statistical modeling despite meeting the volume threshold — returns to the decision workflow before proceeding.

---

## 8. Post-Implementation Review & Remediation

The PIR is completed at phase close, before sign-off.

| Item | Expectation | Actual | Finding | Severity | Remediation | Status |
|---|---|---|---|---|---|---|
| 1. Anomaly signals owned by Sourcing module | `sourcing.anomaly_signals` table and Sourcing-owned runtime; no anomaly logic in Platform Core (INV-003) | Stage 3 implementation and Stage 6 integrated acceptance confirm module ownership; platform core remains domain-neutral | None | None | None | **Satisfied** |
| 2. Deterministic baselines exist for all accepted use cases | Configurable YAML thresholds; testable as pure functions (INV-010) | Stage 2 implements and tests `price_deviation`, `lead_time`, and `response_time`; Stage 6 independently recomputes all three | None | None | None | **Satisfied** |
| 3. ML gate documented | Data suitability assessment covers each use case with explicit outcome (INV-017) | Stage 1 assessment filed; D-04 approved all three use cases for offline evaluation | Synthetic-only evidence is not production representativeness | Retain synthetic limitation in all M4 evaluation records; require real data before production claims | Informational limitation retained | **Satisfied with limitation** |
| 4. ML models evaluated against baselines (if approved) | Precision, recall, F1 documented; improvement threshold applied (INV-011) | Stage 4 evaluated Isolation Forest against deterministic baselines; all three outcomes are `DOES_NOT_CLEAR_THRESHOLD` | No candidate qualifies for operational integration | Keep deterministic baselines as operational output; revisit only with approved evidence | No remediation required | **Satisfied; no ML integration** |
| 5. Schema stability contract | `sourcing.anomaly_signals` has no ML-internal columns in the primary identity (INV-006) | Migration `0009` and `v_anomaly_signals` expose stable business identity and evidence; no ML-specific identity fields | None | None | None | **Satisfied** |
| 6. No exception-workflow columns introduced | No status, assignee, or resolution fields in `anomaly_signals` (INV-012) | Migration `0009` contains no exception-workflow state; Stage 3 schema evidence verifies the contract | None | None | None | **Satisfied** |
| 7. `analytics_sourcing` view added | `v_anomaly_signals` readable by `bopf_bi_reader`; not a source of truth (INV-006) | Stage 3 migration grants view-only access; Stage 6 reads the view and verifies base-table denial | None | None | None | **Satisfied** |
| 8. DVC/MLflow scope respected | MLflow only per approved M4-D06 Option B; DVC remains deferred (INV-017 · INV-003) | Stage 5 records the local file-backed run; `mlflow` is in the optional `ml` extra; no DVC initialization or remote store | Local MLflow run is Git-ignored development evidence, not durable production tracking | Keep the local-store and no-DVC limits explicit; require new approval for production tooling | Accepted M4 limitation | **Satisfied with limitation** |
| 9. Worker pattern preserved | Anomaly detection runs as a registered worker handler; no in-API execution (INV-008) | Stage 3 handler registration and Stage 6 API submission plus worker execution verify the boundary | None | None | None | **Satisfied** |
| 10. Quality gates pass | Ruff, Mypy, and Pytest | Stage 6: Ruff format and lint passed; Mypy passed; full PostgreSQL-backed suite reported 1720 passed, 1 deselected, 59 warnings; coverage 94.24% against the 70% floor | One qualification-marked test remains deselected by project configuration | Preserve the qualification suite as a separately selected check when relevant | Existing configured exclusion disclosed; no blocking failure | **Satisfied** |
| 11. No new platform-wide dependencies | ML libraries remain scoped to offline ML engineering (INV-003 · INV-017) | `scikit-learn` and `mlflow` are in the optional `ml` extra; runtime dependency list unchanged | None | None | None | **Satisfied** |
| 12. M5 readiness | Anomaly signals carry sufficient business context for narrative generation; schema stable (INV-014) | Stage 6 reconciles the signal API/view; evidence carries observed metric, baseline context, source, job, correlation, and period lineage | M5 narrative generation is not part of M4 and is not authorized by this readiness finding | M5 may consume the stable signal contract under its own approved scope and human-review rules | Scope boundary retained | **Ready as an input contract; no M5 authorization** |

---

## 9. Phase Closure Conditions

The phase cannot close until:

- All Batch 1–2 decisions have a final approved or rejected status.
- Batch 3 decisions are final (or moot if D-04 rejects ML introduction).
- `001-data-foundation`, `002-deterministic-baselines`, and `003-anomaly-persistence` features have passed their stage gates.
- If `004-ml-evaluation` and `005-ml-reproducibility` were activated, they have passed their gates.
- The Post-Implementation Review is complete with all material findings dispositioned.
- Quality gates (Ruff, Mypy, Pytest) pass on the full test suite.
- Phase exit criteria (§1) have reproducible evidence.
- Anomaly detection jobs satisfy INV-008 (worker execution), INV-009 (idempotency), and INV-014 (traceability) — verified by test evidence.
- Human Project Owner sign-off is recorded.

A phase result of "deterministic baselines only, no ML model introduced" satisfies all exit criteria and is a complete, valid outcome.
