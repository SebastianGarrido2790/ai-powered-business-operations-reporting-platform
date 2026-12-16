# 001 — Historical Synthetic Dataset & Data Suitability Assessment

**Phase:** M4 — Predictive Analytics & Anomaly Detection  
**Status:** Approved — feature specification approved by the project owner 2026-12-14; implemented for M4 Stage 1 on 2026-12-16  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Governing decisions:** D-01 (approved — Batch 1), with D-02 (threshold/fallback semantics) as the downstream consumer  
**Governing requirements:** PRD §8.4 (ML introduction gate), PRD NFR-DAT-05 (synthetic distinguishability), Roadmap §3 M4 (historical data suitability)  
**Execution stage:** Stage 1 per implementation plan §7  
**Decision status affecting this spec:** D-01 approved 2026-12-14. D-04 remains a separate gate; this feature does not approve ML.

---

## 1. Purpose, context, and expected outcome

### Purpose

Produce the historical dataset and the documented data suitability assessment that M4 needs before any deterministic baseline or ML evaluation can be judged. The dataset is a deliberate, clearly labelled reference fixture: it exists to test detection infrastructure and to let the project owner decide, per use case, whether ML work is justified.

### Context and problem

No historical dataset exists in the repository. `data/synthetic/` and `data/sourcing/landing/` are effectively empty, and `evaluation/ml/` holds only placeholders. The ML introduction gate in PRD §8.4 cannot be evaluated without a representative history: it requires at least 12 months of relevant delivery history per supplier or category, a documented quality assessment, and an established deterministic baseline.

The M2 ingestion pipeline can already accept CSV/XLSX and REST-stub input into the curated sourcing entities, so this feature is not about building an ingestion pathway. The open work is deciding *what* history to generate, how to make its limitations explicit, and how to document suitability per use case so the D-04 gate has an auditable basis.

### Expected outcome

- A deterministic, regenerable 18-month synthetic sourcing history across 12 suppliers and 3 categories, covering suppliers, requisitions, quotes, purchase orders, and deliveries.
- Labelled anomalies injected per use case at a documented rate and severity mix, with ground-truth positions recorded in a committed manifest.
- Bounded data-quality edge cases that exercise the D-02.1 supplier → category fallback and the `INSUFFICIENT_DATA` outcome.
- A narrative data suitability assessment in this feature folder that answers the D-04 questions per use case and states a verdict.
- Ingestibility through the existing connector/worker path, with every record visibly synthetic.

### Requirements addressed

PRD §8.4; PRD NFR-DAT-05; Roadmap §3 M4 ("Historical data suitability is assessed and documented"); M4 exit criteria 1–2; M4-D01.

---

## 2. Scope

### Included

- A dataset generator that emits the five curated sourcing entity types as connector inputs.
- Dataset composition rules: horizon, supplier/category mix, volume bands, currency mix, and relationship structure.
- Anomaly injection and label design for the three candidate use cases (price deviation, lead-time deviation, response-time deviation), independent per use case.
- Synthetic identity and origin labelling on every record.
- A committed dataset manifest describing parameters, counts, anomaly positions/labels, seed, cutoff, and a parameters hash.
- A data suitability assessment document per use case, with explicit limitations.
- Verification that the generated data ingests through the existing pipeline without schema change.
- A regeneration/equality check proving determinism for identical parameters.

### Excluded

- Deterministic anomaly baseline algorithms, thresholds, and classification output — owned by SDD `002-deterministic-baselines`.
- Anomaly result persistence, views, and API routes — owned by SDD `003-anomaly-persistence`.
- ML model code, feature engineering, training, and evaluation — owned by SDD `004-ml-evaluation` and gated by D-04.
- DVC, MLflow, or any reproducibility toolchain — conditional on D-06; not part of this feature.
- New ingestion mechanisms, new connector types, schema migrations, or changes to required M2 fields.
- Real supplier identities, real ERP/CRM connections, or production data.
- Exception-workflow tables, statuses, assignment, or resolution fields (M6 scope).
- Changes to KPI formulas, SLA catalogs, analytics refresh, reports, or API contracts.

---

## 3. Functional requirements

Requirements are written in EARS form and are traceable by ID.

### Dataset generation and composition

- **FR-DF-01** — When the generator is invoked with the declared parameters and seed, it shall produce the complete dataset and manifest without reading wall-clock time or external state.
- **FR-DF-02** — The generator shall produce history spanning 18 consecutive months ending at one fixed data cutoff date.
- **FR-DF-03** — The dataset shall contain 12 suppliers distributed across 3 categories, with a per-category distribution that includes at least one category holding an intentionally thin supplier.
- **FR-DF-04** — The dataset shall emit all five entity types — supplier, requisition, quote, purchase order, and delivery — with the attributes needed by the three candidate use cases and the existing KPI engine.
- **FR-DF-05** — Each purchase order shall relate to a requisition and supplier; each quote shall relate to a requisition and supplier; each delivery shall relate to a purchase order. Where an entity is intentionally unlinked for an edge case, the manifest shall record it.
- **FR-DF-06** — The dataset shall use at least two ISO currencies, with one dominant currency and one minority currency, and shall not perform currency conversion.
- **FR-DF-07** — While generating, the generator shall target the volume bands in §4.2 and shall record actual counts in the manifest.

### Synthetic identity and provenance

- **FR-DF-08** — Every record shall carry a distinguishing synthetic source identifier and `data_origin = "synthetic"`, and every supplier code shall carry a synthetic prefix, so synthetic data is separable from real business data at every layer (NFR-DAT-05).
- **FR-DF-09** — The manifest shall record the source identifier, the synthetic prefix convention, the dataset parameters, and the parameters hash, so a future reader can distinguish and reproduce the dataset.

### Anomaly labelling

- **FR-DF-10** — For each of the three use cases, the generator shall inject labelled anomalies at approximately 8% of that use case's eligible records, independent of the other use cases (no cross-labelling).
- **FR-DF-11** — The severity mix of injected anomalies shall be approximately 20% HIGH, 50% MEDIUM, and 30% LOW per use case.
- **FR-DF-12** — Injected anomalies shall span at least two magnitude classes — clearly separable ("strong") and near-typical ("subtle") — so that neither the deterministic baseline nor a candidate model is trivially perfect and measurable improvement remains possible.
- **FR-DF-13** — The manifest shall record, for every labelled anomaly, a stable business key, the use case, the severity, the magnitude class, and the expected deviating metric, without importing any detection code.
- **FR-DF-14** — Anomaly labels shall live only in the manifest (evaluation ground truth) and shall not be written into the curated business tables or used to derive operational state.

### Data quality edge cases

- **FR-DF-15** — The dataset shall include at least two intentionally thin suppliers whose eligible records per use case fall below the D-02 minimum sample threshold, so the supplier → category fallback is exercised.
- **FR-DF-16** — The dataset shall include at least one supplier/use-case combination with no eligible records in the evaluation window, so the `INSUFFICIENT_DATA` outcome is exercised rather than fabricated.
- **FR-DF-17** — The dataset shall include, on a small and documented share of records: a missing committed delivery date or missing actual delivery date, a partial delivery, a cancelled purchase order, and a supplier with no activity in the most recent period. These cases shall be identified in the manifest.
- **FR-DF-18** — Records with missing or unusable key fields shall remain ingestible as `NULL`/unmeasurable rather than being silently defaulted or fabricated.

### Ingestion compatibility

- **FR-DF-19** — When the generated dataset is submitted through the existing ingestion path, all emitted records shall pass structural validation and promotion, with no `ERROR`-severity quarantine for records the manifest marks as expected-valid.
- **FR-DF-20** — The dataset shall not require a new ingestion mechanism, a new connector type, a new schema migration, or a change to required M2 fields.
- **FR-DF-21** — Re-submitting the same generated dataset shall be idempotent: identical business keys shall not create duplicate curated business effects (INV-009).

### Data suitability assessment

- **FR-DF-22** — The feature shall produce a narrative data suitability assessment in this feature folder, with one section per candidate use case.
- **FR-DF-23** — For each use case, the assessment shall report: eligible data-point count (total and per supplier/category), missing-data rate for key fields, observed variability and anomaly/normal separability, and the labelled anomaly rate compared with the D-04 5–10% expectation.
- **FR-DF-24** — For each use case, the assessment shall state an explicit verdict — `PROCEED`, `PROCEED_FOR_SUBSET`, or `DO_NOT_PROCEED` — and shall carry the dataset's documented limitations into that verdict.
- **FR-DF-25** — The assessment shall state clearly that the dataset is synthetic, that the 12-month threshold is applied to synthetic history, and which realism gaps constrain any conclusion (for example, simplified distributions and absent real supplier behaviour).

---

## 4. Dataset contract

### 4.1 Entity attributes (business view)

The dataset must populate the attributes already held by the curated entities; no new attributes are introduced by this feature.

| Entity | Attributes required by this feature | Notes |
|---|---|---|
| Supplier | synthetic external code, name, country, category | Category drives the D-02.1 fallback |
| Requisition | requisition number, supplier reference, requested date, needed-by date, status | Status uses the existing closed set; `NULL` means unknown |
| Quote | quote number, supplier reference, requisition reference, quoted date, amount, currency, valid-until, lead-time days | Response-time and price-deviation inputs |
| Purchase order | PO number, supplier reference, requisition reference, ordered date, committed delivery date, total amount, currency, status | Lead-time and price-deviation anchor |
| Delivery | delivery number, PO reference, delivered date, quantity, unit | Lead-time deviation input |

Relationships are supplier → requisition/quote/PO → delivery. Entities that cannot be linked for a documented edge case remain unlinked and are recorded in the manifest.

> **Decision (2026-12-16):** the synthetic CSV source does not populate quote
> `lead_time_days`. The validator intentionally accepts only true integers for
> that canonical target and CSV cells are strings; mapping it would quarantine
> every quote row. The M4 use cases derive lead time from delivery
> committed-vs-delivered dates, so the curated quoted lead time is `NULL`. No
> production code, connector, or required-field change is made. See
> `plan.md` §1.5.

### 4.2 Volume and composition

| Dimension | Target |
|---|---|
| Horizon | 18 consecutive months, one fixed cutoff |
| Suppliers | 12 across 3 categories (for example 5 / 4 / 3) |
| Categories | 3, with at least one thin supplier in a category that still has enough aggregate history for fallback |
| Requisitions | ~430 |
| Quotes | ~600 |
| Purchase orders | ~430 |
| Deliveries | ~450 (includes partial-delivery cases) |
| Currencies | 2 (dominant plus minority) |
| Thin suppliers | 2, each below the D-02 minimum sample threshold per use case |
| Inactive supplier | 1 with no activity in the final period |
| Anomalies | ~8% of eligible records per use case; severity 20/50/30; strong/subtle magnitude mix |

Volume is given as bands with a generator-declared tolerance; the manifest records actual counts. The bands must be wide enough to absorb anomaly and edge-case records but tight enough that the 12-month history requirement is demonstrably met for the non-thin suppliers.

### 4.3 Eligible records per use case

| Use case | Eligible record | Required inputs |
|---|---|---|
| Price deviation | Purchase order with a linked quote | quote amount, PO amount, currency |
| Lead-time deviation | Delivery with committed and actual dates | committed delivery date, delivered date |
| Response-time deviation | Quote linked to a requisition | requested date, quoted date |

A record missing a required input is not eligible for that use case and is excluded from the numerator and denominator; it is not treated as normal or anomalous.

### 4.4 Anomaly label manifest

The manifest is the evaluation ground truth. It is committed, human-readable, and machine-diffable, and contains at minimum:

- dataset parameters (horizon, counts, seed, cutoff, category distribution, injection rates, severity mix);
- a parameters hash that changes when any effective parameter changes;
- per-entity actual counts;
- a list of labelled anomalies, each with a stable business key, use case, severity, magnitude class, and the metric expected to deviate;
- a list of documented edge cases (thin suppliers, inactive supplier, missing dates, partial deliveries, cancelled PO, unlinked entities).

The manifest must not be required by, or written into, the operational tables.

### 4.5 Determinism and regeneration

- For identical parameters, the generated data files and the manifest shall be byte-identical across runs and machines with the same declared inputs.
- The generator shall use a fixed seed and a fixed cutoff; it shall not depend on the current date or on environment-specific randomness.
- Regenerated files are not committed; the generator, its documentation, and the manifest are committed. Generated output is stored under a gitignored location.

---

## 5. Data suitability assessment

The assessment is the approval artifact for the D-04 gate. It is a narrative report in this feature folder (see §6) and has one section per use case plus a synthesis.

For each use case it must answer the four D-04 questions explicitly:

1. **Data points** — how many eligible supplier × period observations exist, and how they distribute across suppliers and categories.
2. **Missing data** — the missing-data rate for each key field, and whether the remainder is sufficient to classify.
3. **Variance and separability** — whether normal and anomalous values are distinguishable, described in business terms rather than by model internals.
4. **Labelled anomaly rate** — the fraction of eligible records labelled anomalous, compared with the D-04 expectation of at least 5–10%.

It must then state a per-use-case verdict (`PROCEED`, `PROCEED_FOR_SUBSET`, `DO_NOT_PROCEED`) and a synthesis that names which use cases, if any, are candidates for the D-04 gate. The assessment must also record the dataset limitations from §4.5 and their effect on confidence.

The assessment does not itself authorise ML work. It is an input to the D-04 human decision.

---

## 6. Deliverables and location

| Deliverable | Location expectation |
|---|---|
| Dataset generator | Under `data/synthetic/` (D-01), tracked despite the `data/` ignore rule — see FLAG-2 |
| Dataset documentation (parameters, regeneration instructions, limitations) | `data/synthetic/README.md` alongside the generator (D-01) |
| Dataset manifest (committed ground truth) | `data/synthetic/` (committed; generated data files ignored) |
| Data suitability assessment | `reports/docs/phases/m4/001-data-foundation/data_suitability_assessment.md` |
| Verification evidence | `reports/docs/phases/m4/verification/001_data_foundation_verification.md` |

Generated CSV/data files are not committed. Only the generator, README, manifest, assessment, and evidence are tracked.

---

## 7. Non-functional requirements

- **Determinism:** identical parameters produce identical data files, counts, labels, and manifest bytes; no wall-clock or unseeded randomness.
- **Synthetic distinguishability:** every record is visibly synthetic by source identifier, code prefix, and origin marker (NFR-DAT-05).
- **Security:** no secrets, credentials, or real personal/business data in the dataset, generator, manifest, or documentation.
- **Compatibility:** no schema migration, route, permission, manifest-of-module, or M2 persistence contract change; no change to required fields.
- **Performance:** generation and ingestion of the full dataset complete within the standard test/runtime budget; no sleep-based waits.
- **Maintainability:** generation parameters are declarative and central; changing a parameter changes the manifest hash and the documented composition.
- **Auditability:** the manifest and assessment make the dataset's provenance, labels, and limitations traceable without reading generator internals (INV-014).

---

## 8. Edge cases and error handling

### Expected edge cases

- A thin supplier falls back to its category baseline; the signal records `baseline_basis = category`.
- A supplier/use case with no eligible records yields `INSUFFICIENT_DATA`, not a fabricated signal.
- A delivery missing a committed or actual date is unmeasurable for lead time and excluded from that use case's count.
- A partial delivery is handled as a delivery record; it is not duplicated or merged.
- A cancelled purchase order is present for status coverage and excluded from spend/lead-time expectations where the KPI contract excludes it.
- Mixed currencies are preserved as exact amounts with ISO codes; no conversion is applied.
- Unlinked entities (for example a requisition without a quote) remain unlinked and are recorded in the manifest.

### Failure behavior

- **Invalid parameters** (for example inconsistent counts, unsupported category distribution, injection rate outside the approved range): the generator shall fail before writing any output, with a clear non-secret diagnostic.
- **Partial write:** the generator shall write atomically; a failed run shall leave no partial dataset presented as complete.
- **Manifest mismatch:** if generated counts or labels do not match the manifest, regeneration and ingestion verification shall fail rather than silently proceed.
- **Ingestion failure for an expected-valid record:** the deviation shall be surfaced as a defect in this feature, not absorbed as an accepted warning.
- **Replay:** re-submission shall not duplicate curated business effects; retries are safe (INV-009).

---

## 9. Constraints and governing decisions

- **M4-D01 (approved)** — 18-month programmatic synthetic dataset, injected labelled anomalies, explicit limitations, existing ingestion path, synthetic source identifier.
- **D-02 / D-02.1 (approved)** — deterministic baselines consume this data; the dataset must expose thin-supplier and insufficient-data cases and must not itself classify.
- **PRD §8.4** — 12-month history, documented quality, deterministic baseline before ML; the assessment reports against these.
- **PRD NFR-DAT-05** — synthetic data distinguishable at every layer.
- **INV-003** — all dataset work belongs to Sourcing; no Sourcing-specific data in Platform Core.
- **INV-006** — PostgreSQL remains authoritative; the manifest is not an operational store.
- **INV-009** — replay-safe ingestion.
- **INV-010** — labels and metrics are deterministic, testable, and traceable; the dataset enables evaluation, not authority.
- **INV-014** — provenance and correlation identifiers are preserved for synthetic records.
- **INV-017** — no DVC, MLflow, or new infrastructure in this feature; D-06 governs that separately.
- **Source isolation (FLAG-3)** — the dedicated synthetic CSV source is loaded in isolation from `erp_master_data`; loading both against the same database would create separate curated rows per source and pollute counts.

---

## 10. Acceptance criteria

- [ ] **AC-01** — The generator produces the dataset and manifest from declared parameters and seed, with no wall-clock or external-state dependency.
- [ ] **AC-02** — The dataset spans 18 consecutive months ending at one fixed cutoff, with 12 suppliers across 3 categories.
- [ ] **AC-03** — All five entity types are present with the §4.1 attributes and §4.2 volume bands; actual counts are in the manifest.
- [ ] **AC-04** — Every record carries the synthetic source identifier, `data_origin = "synthetic"`, and the synthetic supplier prefix.
- [ ] **AC-05** — Each use case has labelled anomalies at ~8% of its eligible records, independent across use cases, with a ~20/50/30 severity mix and strong/subtle magnitude classes.
- [ ] **AC-06** — The manifest lists every labelled anomaly by stable business key, use case, severity, and magnitude class, plus every documented edge case.
- [ ] **AC-07** — At least two thin suppliers exercise the supplier → category fallback, and at least one supplier/use case yields `INSUFFICIENT_DATA`.
- [ ] **AC-08** — The bounded quality cases (missing dates, partial delivery, cancelled PO, inactive supplier) are present and recorded in the manifest.
- [ ] **AC-09** — The dataset ingests through the existing path with no `ERROR` quarantine for expected-valid records, no new connector/migration/required-field change, and idempotent replay.
- [ ] **AC-10** — Regenerating with identical parameters produces byte-identical data files and manifest; a changed parameter changes the manifest hash.
- [ ] **AC-11** — The suitability assessment exists in this feature folder with one section per use case, all four D-04 questions answered, an explicit verdict per use case, and the documented limitations and synthetic caveat.
- [ ] **AC-12** — Only the generator, README, manifest, assessment, and verification evidence are tracked; generated data files are not committed.
- [ ] **AC-13** — No schema, route, permission, KPI, SLA, analytics, report, or module-manifest change is introduced.
- [ ] **AC-14** — Relevant lint, format, type-check, and test commands pass.

---

## 11. Definition of Done

1. This specification is approved by the project owner, with the flags in §13 resolved (done 2026-12-14).
2. The feature plan and tasks are approved.
3. Explicit implementation authorization is issued.
4. Every acceptance criterion has observable verification evidence (generator run, manifest diff, ingestion run, determinism check, assessment).
5. The suitability assessment is complete and accepted as the D-04 input; the D-04 gate itself remains a separate open decision.
6. No prior-phase test regresses; the full configured test suite passes.
7. Limitations, synthetic-data caveats, and residual risks are reported.

---

## 12. Dependencies and sequencing

- **Requires:** M2 curated entities and ingestion pipeline; M3 analytics inputs (category, status, quoted-on, lead-time attributes).
- **Consumed by:** SDD `002-deterministic-baselines` (baseline inputs and fallback/insufficient-data cases); SDD `003-anomaly-persistence` (signal references); SDD `004-ml-evaluation` (labelled evaluation set); D-04 gate (suitability assessment).
- **Precedes:** all other M4 feature packages.

---

## 13. Resolved flags (formerly open conflicts)

All four flags were reviewed and decided by the project owner on 2026-12-14. They are retained here for traceability.

| Flag | Original conflict | Decision |
|---|---|---|
| FLAG-1 | D-01 "Consequences" placed the assessment in `004`, while plan §7 step 3 and the Candidate Register place it in `001`; the gate order makes `004` circular. | **Resolved:** the assessment belongs to `001`, and the D-01 consequence text is corrected in the implementation plan. |
| FLAG-2 | `.gitignore` ignored all of `data/`, blocking D-01's committed generator and README. | **Resolved:** narrow negations track `data/synthetic/generator.py`, `README.md`, and `manifest.json` while generated data stays ignored. |
| FLAG-3 | "Existing CSV ingest" covered suppliers only; the all-entity path was the ERP stub. | **Resolved:** add a dedicated CSV source (`synthetic_sourcing`) and validation mappings for all five entities — configuration only, no new connector type or migration. The source is loaded in isolation from `erp_master_data`. |
| FLAG-4 | SDD skill default path (`reports/docs/specs/`) vs repository phase layout. | **Resolved:** keep the phase layout `reports/docs/phases/m4/001-data-foundation/`. |

No conflict was found with INV-003, INV-006, INV-009, INV-010, INV-014, INV-017, or NFR-DAT-05.

---

## 14. Approval

**Feature scope:** Accepted in the M4 decision record (D-01, approved 2026-12-14).  
**Feature SDD:** Approved — 2026-12-14 by the project owner, with FLAG-1–4 resolved per §13.  
**Feature plan and tasks:** Approved — 2026-12-14 by the project owner; see [`plan.md`](plan.md) and [`tasks.md`](tasks.md).  
**Implementation authorization:** Granted 2026-12-15; implemented in M4 Stage 1 on 2026-12-16 (see `execution_plan.md` Stage 1 gate).
