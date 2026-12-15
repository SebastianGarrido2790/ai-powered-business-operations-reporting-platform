# 004 — ML Candidate Evaluation Against Deterministic Baselines

**Phase:** M4 — Predictive Analytics & Anomaly Detection  
**Status:** Approved — feature specification approved by the project owner 2026-12-15; implementation not yet authorized  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Governing decisions:** D-04 (approved — Batch 2, conditional gate); D-05 and D-05.1 (approved — Batch 3); D-06 (approved — Batch 3, boundary only); D-01 and D-02/D-02.1 (data and baseline inputs)  
**Governing requirements:** PRD §8.1, §8.4, §10.3, MVP-12, FR-EXC-09; Product Charter §8-D; Roadmap §3 M4; ADR-009, ADR-012, ADR-014; INV-003, INV-010, INV-011, INV-012, INV-014, INV-017  
**Execution stage:** Stage 1 per implementation plan §7  
**Decision status affecting this spec:** D-04, D-05, and D-06 are approved. Activation is conditional per use case on the recorded D-04 approval from the `001` data suitability assessment. This feature is offline evaluation only; it does not approve or implement operational ML integration.

---

## 1. Purpose, context, and expected outcome

M4's deterministic baseline (`002`) classifies sourcing events without ML, and its results can be persisted and exposed (`003`). The remaining M4 question is whether an ML candidate demonstrates measurable improvement over the deterministic baseline for any use case approved by the human D-04 gate.

**Expected outcome:** For each approved use case, a reproducible offline evaluation compares Isolation Forest against the deterministic baseline on the same labelled eligible records and produces a documented verdict against the approved D-05 improvement threshold. Use cases that do not clear the threshold remain deterministic. No ML signals, inference path, or operational integration are introduced.

**Requirements addressed:** PRD §8.4 (ML introduction gate and measurable improvement); Product Charter §8-D (precision and recall); M4 exit criteria 2–6; M4-D04/D-05; INV-010/INV-011.

---

## 2. Scope

### Included

- Recording which use cases are authorized for evaluation from the human D-04 decision on the `001` suitability assessment.
- Offline training and scoring of the approved Isolation Forest candidate per authorized use case.
- Rolling monthly evaluation over every detection month with a full trailing 12-month history, with the candidate fitted only on that historical window.
- Matched comparison with deterministic baseline results on the same eligible labelled records, using manifest ground truth only for scoring.
- Precision, recall, F1, confusion counts, coverage/exclusion counts, threshold verdicts, and documented limitations in a committed evaluation report.
- Deterministic rerun verification for the declared configuration.

### Excluded

- Operational ML integration: no ML signals persisted in `sourcing.anomaly_signals`, no view/API/schema changes, no worker or job changes, no production inference service, and no automated business action.
- MLflow, DVC, experiment-tracking tooling, or reproducibility platform setup — owned by `005-ml-reproducibility` if activated under D-06.
- Replacing, altering, or retuning the deterministic baseline, its threshold catalog, or its classification rules.
- Supervised models, other candidate algorithms, hyperparameter search on evaluation labels, or feature/model changes outside the approved Isolation Forest candidate.
- Modifying the synthetic dataset, generator, labelling manifest, or suitability assessment (`001`).
- Exception workflow, notifications, UI, report narrative generation, or LLM features.
- Real supplier data, production deployment, or claims of real-world performance from synthetic evaluation.

---

## 3. Functional requirements

Requirements are written in EARS form and are traceable by ID.

### Activation and scope

- **FR-ML-01** — The feature shall evaluate only the use cases explicitly recorded as approved by the human D-04 gate decision following the `001` suitability assessment, and shall record that approved use-case set in its output.
- **FR-ML-02** — If no use case is approved, the feature shall run no model training or scoring and shall produce a report documenting that deterministic baselines remain the operational output.
- **FR-ML-03** — The feature shall consume the committed synthetic dataset manifest and its ground-truth labels, and the existing deterministic baseline capability, without modifying either (D-01, D-02).

### Evaluation protocol

- **FR-ML-04** — For each approved use case, the feature shall evaluate the approved candidate model — Isolation Forest — as one model per use case, without replacing or changing deterministic baseline behavior.
- **FR-ML-05** — The evaluation shall cover every detection calendar month in the synthetic history that has a full trailing 12-month baseline window available under the `002` window rules.
- **FR-ML-06** — For each detection month, the candidate model shall be fitted only on eligible records in that month's trailing 12-month baseline window; ground-truth labels and detection-month records shall not be used for fitting.
- **FR-ML-07** — Ground-truth labels from the manifest shall be used only for scoring; manifest-labelled anomalies shall be positives and other eligible records in the evaluation set shall be negatives, matched to records by the stable business key recorded in the manifest.
- **FR-ML-08** — Both the deterministic baseline and the candidate model shall be scored on the same matched set of eligible candidate records that have a manifest label status and a resolved deterministic classification (`ANOMALY` or `NORMAL`).
- **FR-ML-09** — Records with deterministic `INSUFFICIENT_DATA`, and records that are unmeasurable, unlinked, ineligible, or otherwise not eligible candidates, shall be excluded from the metric comparison and their counts shall be reported separately.
- **FR-ML-10** — For each approved use case, the feature shall compute precision, recall, and F1 for both the deterministic baseline and the candidate model over the matched set, together with true-positive, false-positive, false-negative, and true-negative counts; metrics shall be aggregated across all matched candidate records over the evaluated months.

### Improvement threshold and verdict

- **FR-ML-11** — A use case shall be recorded as `CLEARS_THRESHOLD` only when candidate precision is greater than or equal to deterministic baseline precision, candidate recall is greater than or equal to deterministic baseline recall, and candidate F1 exceeds deterministic baseline F1 by at least 5 percentage points on the matched evaluation set (D-05).
- **FR-ML-12** — Otherwise, an evaluated use case shall be recorded as `DOES_NOT_CLEAR_THRESHOLD`; a use case that cannot be evaluated for a documented data or protocol reason shall be recorded as `NOT_EVALUATED` with that reason.
- **FR-ML-13** — Where a metric cannot be computed because its denominator is zero, the feature shall report the metric as undefined and the use case shall not be recorded as `CLEARS_THRESHOLD`.

### Reporting, reproducibility, and safety

- **FR-ML-14** — The feature shall produce a committed evaluation report in this feature folder containing, per approved use case: gate status, evaluated period range and month count, matched-set and exclusion counts, deterministic and candidate confusion counts and precision/recall/F1, threshold comparison, verdict, and documented limitations.
- **FR-ML-15** — The report shall state that the evaluation uses synthetic data and that clearing a synthetic-data threshold is not evidence of production performance or authorization to integrate the model.
- **FR-ML-16** — The feature shall record the dataset/manifest identity, candidate configuration and hyperparameters, random seed, and baseline contract/version used for the run, and identical declared inputs shall produce identical metrics and verdicts on rerun.
- **FR-ML-17** — The evaluation shall execute offline and without operational side effects: it shall not write to application or analytical tables, submit jobs, call API routes, emit operational signals, or invoke external services.
- **FR-ML-18** — Outputs and diagnostics shall contain no secrets, credentials, real personal/business data, or raw configuration dumps; failures shall produce sanitized, actionable messages.

---

## 4. Evaluation result contract

Each evaluated use case has one result envelope with these business-level outcomes:

| Field | Contract |
|---|---|
| Approval status | D-04 gate approval recorded for the use case (or absent/excluded) |
| Outcome | `CLEARS_THRESHOLD`, `DOES_NOT_CLEAR_THRESHOLD`, or `NOT_EVALUATED` |
| Evaluated periods | Detection months with full trailing 12-month history; count |
| Matched set | Count of candidate records scored by both methods |
| Excluded counts | `INSUFFICIENT_DATA` candidates plus unmeasurable/unlinked/ineligible records, reported separately |
| Deterministic metrics | Precision, recall, F1, TP/FP/FN/TN |
| Candidate metrics | Precision, recall, F1, TP/FP/FN/TN |
| Threshold check | Explicit pass/fail for precision, recall, and F1 uplift (≥ 5 percentage points) |
| Reason | Required for `NOT_EVALUATED`; optional notes for other outcomes |
| Provenance | Dataset/manifest identity, configuration/hyperparameters, seed, baseline version |

- `CLEARS_THRESHOLD` means only that the model may be considered for separate integration approval; it does not activate ML operationally.
- Metric values are deterministic point estimates on the synthetic labelled evaluation set; no confidence interval or real-world generalisation claim is required.

---

## 5. Edge cases and error behavior

- No use case approved by D-04 → no training or scoring; report records deterministic-only closure.
- Approved use case lacks eligible labels, matched records, or at least one evaluable month with full 12-month history → `NOT_EVALUATED` with explicit reason; no fabricated metrics.
- Deterministic baseline abstains (`INSUFFICIENT_DATA`) on a record → record excluded from metric comparison but counted in exclusions.
- A metric denominator is zero (no predicted positives or no labelled positives) → metric reported as undefined and use case does not clear the threshold.
- Missing or inconsistent dataset/manifest, unreadable configuration, invalid hyperparameters, or unsupported use case → evaluation fails before completing with a sanitized diagnostic; no partial report or artifacts are presented as complete.
- Rerun with identical declared inputs produces different metrics/verdict → reproducibility verification fails and the deviation is reported.
- Unapproved use case appears in the dataset → excluded from evaluation and scoring.
- Model clears threshold on synthetic data → verdict is recorded, but no operational integration, persistence, or inference path is created.

---

## 6. Non-functional requirements and constraints

- **Authority and boundaries:** Evaluation logic belongs to the Sourcing/ML evaluation scope, not Platform Core or runtime API/worker dependencies; deterministic baseline rules remain authoritative (INV-003, INV-010, ADR-009).
- **ML safety:** ML output is a probabilistic signal only; the evaluation itself creates no consequential action and surfaces results for human decision (INV-011, INV-012).
- **Reproducibility and auditability:** Declared inputs, seed, configuration, and dataset identity determine reported results; provenance is recorded without external tracking tools in this feature (INV-014, D-06 boundary with `005`).
- **Security:** Only synthetic data and committed manifests are processed; no secrets or real personal data in inputs, outputs, or diagnostics (NFR-DAT-05).
- **Compatibility and infrastructure:** No schema/migration, API, worker, permission, curation, KPI/SLA/analytics/report, or ingestion change. ML dependencies remain scoped to ML engineering and are not runtime API/worker dependencies (INV-017).
- **Verification:** Offline/unit verification covers gate enforcement, leakage prevention, matched-set exclusion, metric math, threshold boundaries, determinism, report completeness, and no-operational-side-effect boundaries.

---

## 7. Acceptance criteria

- [ ] **AC-01** — Only D-04-approved use cases are evaluated; no approval yields deterministic-only closure with no training/scoring.
- [ ] **AC-02** — Evaluation consumes the synthetic dataset/manifest and existing deterministic baseline rules without modifying them.
- [ ] **AC-03** — Isolation Forest is evaluated once per approved use case across every detection month with a full trailing 12-month window, fitted only on that historical window with no label leakage.
- [ ] **AC-04** — Both methods are scored on the same matched resolved records; `INSUFFICIENT_DATA` and ineligible/unmeasurable records are excluded from metrics and counted separately.
- [ ] **AC-05** — Per-use-case precision, recall, F1, TP/FP/FN/TN are computed correctly on the matched set.
- [ ] **AC-06** — `CLEARS_THRESHOLD` is assigned only when precision ≥ baseline precision, recall ≥ baseline recall, and F1 uplift ≥ 5 percentage points; undefined metrics and non-qualifying cases do not clear.
- [ ] **AC-07** — The evaluation report contains all §4 fields, outcomes, reasons, and synthetic-data/limitation statements per approved use case (or the no-approval closure).
- [ ] **AC-08** — Declared inputs/config/seed/dataset provenance are recorded and identical reruns produce identical metrics and verdicts.
- [ ] **AC-09** — The feature produces no operational database writes, API/worker/schema changes, jobs, signals, or external service calls, and exposes no secrets.
- [ ] **AC-10** — Invalid/missing inputs and reproducibility deviations fail closed with sanitized diagnostics and no partial artifact presented as complete.
- [ ] **AC-11** — No existing deterministic baseline, persistence, API, KPI/SLA/analytics/report, dataset, or ingestion behavior regresses; quality gates and scoped-dependency checks pass.

---

## 8. Definition of Done, dependencies, and approval

### Definition of Done

1. This specification is approved by the project owner.
2. Plan and tasks are approved and explicit implementation authorization is issued.
3. Every acceptance criterion has observable test or execution evidence, including the committed evaluation report, metric/threshold tests, determinism rerun, and no-side-effect boundary checks.
4. Relevant quality gates pass and no prior behavior regresses.
5. Limitations, skips, synthetic-data caveats, and residual risks are reported.

### Dependencies

- **Requires:** D-04 per-use-case approval from the `001` suitability assessment; `001` synthetic dataset and committed manifest; `002` deterministic baseline implementation and threshold catalog; D-05 approved model/threshold.
- **Boundary with `005`:** MLflow/DVC tracking and reproducibility tooling are excluded here and owned by `005-ml-reproducibility` if activated under D-06.
- **Consumed by:** A separate human decision on any operational ML integration; `005` if activated; M4 phase closure evidence.

### Resolved clarifications (2026-12-15)

| Point | Decision |
|---|---|
| Deliverable boundary | Offline evaluation only; no ML persistence, inference worker, or API changes |
| D-04 gate | Conditional per use case on recorded human approval from the `001` assessment; none approved → deterministic-only closure |
| Evaluation set | Matched eligible records with manifest label status and resolved deterministic classification; abstentions/ineligible excluded and reported separately |
| Periods and fitting | Rolling monthly over every detection month with full trailing 12-month history; candidate fitted only on that baseline window, labels scoring-only |
| Boundary with 005 | 004 owns evaluation logic/report; MLflow, DVC, and `params.yaml` tooling owned by 005 |

### Approval

**Feature spec:** Approved — 2026-12-15 by the project owner.  
**Feature plan and tasks:** Approved — 2026-12-15 by the project owner.  
**Implementation authorization:** Not granted.
