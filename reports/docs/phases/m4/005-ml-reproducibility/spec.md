# 005 — ML Experiment Tracking and Reproducibility Tooling

**Phase:** M4 — Predictive Analytics & Anomaly Detection  
**Status:** Approved — feature specification approved by the project owner 2026-12-15; implementation not yet authorized  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Governing decisions:** D-06 (approved — Batch 3, Option B: MLflow only, DVC deferred); D-05 and D-05.1 (approved — Batch 3, hyperparameter governance in `params.yaml`); D-04 (activation gate); D-01 and D-02/D-02.1 (data and baseline inputs); SDD `004` boundary  
**Governing requirements:** PRD §8.1, §8.4; ADR-012, ADR-014; INV-003, INV-006, INV-010, INV-011, INV-014, INV-017  
**Execution stage:** Conditional Stage 1 per implementation plan §7  
**Decision status affecting this spec:** D-06 and D-05/D-05.1 are approved. Activation is conditional: this feature activates only when `004-ml-evaluation` evaluates at least one use case approved by the human D-04 gate. If `004` closes deterministic-only, this feature does not activate and introduces no MLflow or `params.yaml` changes.

---

## 1. Purpose, context, and expected outcome

`004` evaluates Isolation Forest offline against the deterministic baselines and produces an evaluation report. `005` adds the approved reproducibility tooling for those evaluations: a canonical hyperparameter record and local MLflow experiment tracking.

**Expected outcome (when activated):** `params.yaml` is the single source of Isolation Forest hyperparameters consumed by `004` evaluation; an opt-in tracked evaluation run records complete parameters, per-use-case metrics, provenance, and the evaluation report artifact in a local file-backed MLflow store. Untracked evaluation remains MLflow-free. DVC remains deferred; no tracking server, model registry, or operational ML integration is introduced.

**Requirements addressed:** PRD §8.4; D-05.1/D-06; ADR-014 (DVC deferral and MLflow boundary); INV-014, INV-017.

---

## 2. Scope

### Included

- Enforcing the activation condition against `004` actually evaluating at least one D-04-approved use case, and recording a no-change closure when not activated.
- Defining and populating `params.yaml` as the canonical Isolation Forest hyperparameter source consumed read-only by `004`.
- Opt-in MLflow tracking of an evaluation run to a local file-backed store, with no server or remote backend.
- Logging effective parameters, seed, dataset/manifest identity, baseline/evaluation provenance, per-use-case metrics and verdicts, and the evaluation report artifact.
- Recording the MLflow run identifier in tracked evidence/report output.
- Fail-closed behavior for invalid parameters or incomplete/failed tracking, and sanitized diagnostics.
- Scoping MLflow to ML/development tooling only, with no runtime or operational side effects.

### Excluded

- DVC initialization, remotes, pipeline stages, `.dvc` files, or DVC execution; DVC remains deferred under D-06 and the existing `dvc.yaml` remains an unused scaffold.
- MLflow tracking servers, remote artifact stores, database servers, hosted services, authentication infrastructure, or external network calls.
- MLflow Model Registry, registered models, lifecycle stages, model binaries, model serving, production inference, deployment, or automated business actions.
- Operational ML integration: no persistence in `sourcing.anomaly_signals`, schema/view/API/worker/job changes, or signal emission.
- Changing `004` evaluation logic, model selection, metrics, threshold, baseline rules, deterministic classifications, dataset/manifest, or suitability assessment.
- Hyperparameter tuning on evaluation labels, supervised models, other algorithms, real supplier data, exception workflow, UI, notifications, LLM features, or M5 narratives.

---

## 3. Functional requirements

Requirements are written in EARS form and are traceable by ID.

### Activation and boundaries

- **FR-RP-01** — The feature shall activate only when `004-ml-evaluation` evaluates at least one use case approved by the D-04 gate; if no use case is approved or `004` closes deterministic-only, the feature shall not activate and shall create no MLflow or `params.yaml` changes.
- **FR-RP-02** — When not activated, the feature shall record or document deterministic-only closure without MLflow runs, tracking configuration, or parameter changes.
- **FR-RP-03** — When activated, the feature shall provide an opt-in tracked mode for `004` evaluation; when tracking is not requested, evaluation shall remain MLflow-free and its existing behavior, results, and report content shall be unchanged.
- **FR-RP-04** — The feature shall treat `params.yaml` as the single canonical source of Isolation Forest hyperparameters for `004` evaluation and shall not maintain a second authoritative hyperparameter source in evaluation-specific configuration.
- **FR-RP-05** — The feature shall populate `params.yaml` with every model hyperparameter used by the approved Isolation Forest candidate and shall reject missing, duplicate, unknown, or invalid values before evaluation starts; no silent defaults shall be applied.

### Tracked-run contract

- **FR-RP-06** — When tracked mode is requested, the feature shall log exactly one MLflow run per evaluation run to a local file-backed tracking and artifact store, with no tracking server, remote store, database service, or external endpoint.
- **FR-RP-07** — The tracked run shall record effective model hyperparameters, evaluation configuration, random seed, approved use-case set and gate reference, dataset/manifest identity, evaluation and feature-contract versions, baseline contract/version, and evaluation outcome per use case.
- **FR-RP-08** — The tracked run shall record, for each approved use case, the outcome, evaluated period range and month count, matched-set and exclusion counts, deterministic and candidate confusion counts, precision, recall, F1, threshold check, and any reason.
- **FR-RP-09** — The tracked run shall log the generated evaluation report as an artifact and shall expose its MLflow run identifier in tracked result/evidence output.
- **FR-RP-10** — The feature shall not log model binaries, register models or model versions, or create model-lifecycle stages.
- **FR-RP-11** — Tracking shall not alter evaluation calculations, metrics, verdicts, or the substantive report content; the same declared inputs, parameters, and seed shall yield the same evaluation results whether tracked or untracked.
- **FR-RP-12** — If tracking is requested and MLflow is unavailable, misconfigured, cannot write a complete run, or fails to log the report artifact, the tracked execution shall fail closed and report a sanitized failure rather than presenting a partial or stale run as complete.
- **FR-RP-13** — Tracking storage locations shall remain local and ignored by Git; tracked runs, candidates, and diagnostics shall contain no secrets, credentials, real personal/business data, or raw configuration dumps.
- **FR-RP-14** — The feature shall not initialize, configure, or execute DVC, create DVC remotes, or modify DVC scaffolding.

### Safety, dependency, and boundary constraints

- **FR-RP-15** — MLflow shall be an ML/development-only dependency, unavailable to and not imported by runtime API, worker, module-registration, or platform startup paths.
- **FR-RP-16** — Tracking shall be offline with respect to operational systems: no database writes, API calls, job submission, signal emission, or external service calls; it shall read only the committed synthetic inputs and evaluation outputs.
- **FR-RP-17** — Invalid parameter values or tracking failures shall produce sanitized, actionable diagnostics with no partial artifact presented as a complete evaluation or tracked run.

---

## 4. Tracked-run contract

| Field group | Required content |
|---|---|
| Run identity | MLflow run identifier; activation condition satisfied and recorded gate reference |
| Parameters | Effective Isolation Forest hyperparameters from `params.yaml` plus evaluation configuration and random seed |
| Provenance | Approved use-case set, dataset/manifest identity, evaluation/feature versions, baseline contract/version |
| Per-use-case results | Outcome, evaluated periods/months, matched/exclusion counts, deterministic and candidate confusion counts, precision/recall/F1, threshold check, reason |
| Artifact | Generated evaluation report |
| Explicitly absent | Model binaries, registered models/stages, credentials, real data, operational identifiers |

- The local MLflow store is development evidence, not an authoritative business record; committed verification/report references its run identifier.
- `CLEARS_THRESHOLD` in a tracked run still does not authorize or perform operational ML integration.

---

## 5. Edge cases and error behavior

- `004` does not evaluate any D-04-approved use case → `005` stays inactive; no MLflow or `params.yaml` changes; closure documented.
- Tracking not requested → no MLflow import, store write, or run; untracked `004` behavior unchanged.
- `params.yaml` missing, malformed, carries unknown keys, duplicate keys, invalid hyperparameter types/ranges, or omits a required hyperparameter → evaluation fails closed before model fitting or scoring.
- MLflow package or local store unavailable/unwritable, or logging/artifact upload fails mid-run → tracked run fails closed with a sanitized diagnostic; no complete tracked result is reported.
- A tracking configuration attempts a remote server/artifact store or network endpoint → rejected; only local file-backed storage is supported.
- Rerun with identical declared inputs/parameters/seed, tracked or untracked → identical evaluation metrics, verdicts, and substantive report content; only the tracking reference differs.
- A request to use DVC → not supported in this feature; DVC remains deferred under D-06.

---

## 6. Non-functional requirements and constraints

- **Authority and ownership:** Reproducibility tooling supports Sourcing ML engineering only and must not move domain logic into Platform Core or impose dependencies on other modules (INV-003, ADR-014).
- **Infrastructure justification:** MLflow is introduced only for the approved D-06 Option B scope; no server, remote store, or DVC is added (INV-017, ADR-012).
- **Hyperparameter governance:** `params.yaml` is canonical per D-05.1/D-06; evaluation-specific configuration retains only non-hyperparameter settings, and the `004` plan/tasks are amended accordingly before implementation.
- **Reproducibility and traceability:** Parameter, seed, provenance, metric, verdict, and report-artifact linkage is recorded per tracked run (INV-014).
- **Safety:** Tracking records only synthetic-data evaluation evidence; it neither changes deterministic authority nor creates consequential actions (INV-010, INV-011, INV-012).
- **Security and isolation:** Local ignored storage only; no secrets or real data; no runtime dependency exposure.
- **Compatibility:** No schema/migration, API, worker, permission, curation, KPI/SLA/analytics/report, ingestion, dataset, baseline, persistence, or narrative changes.
- **Verification:** Offline tests cover activation/no-activation, parameter validation, opt-in behavior, tracked-run content, failure/incomplete tracking, untracked parity, local-only/no-network boundaries, dependency scoping, and DVC non-use.

---

## 7. Acceptance criteria

- [ ] **AC-01** — `005` activates only when `004` evaluates at least one D-04-approved use case; otherwise closure is documented with no MLflow/`params.yaml` changes.
- [ ] **AC-02** — `params.yaml` is the canonical hyperparameter source consumed by `004`; missing/unknown/invalid/duplicate values fail closed with no silent defaults.
- [ ] **AC-03** — Tracked mode is opt-in; untracked evaluation remains MLflow-free with unchanged results and report content.
- [ ] **AC-04** — A tracked run logs one local file-backed MLflow run with effective hyperparameters, seed, gate/use-case set, dataset/manifest identity, versions, and baseline provenance, with no server or remote store.
- [ ] **AC-05** — Every §4 per-use-case field is recorded in the tracked run.
- [ ] **AC-06** — The evaluation report is logged as an artifact, the run identifier is exposed in tracked evidence, and no model binaries or Model Registry entries are created.
- [ ] **AC-07** — Tracking failures or unavailable/misconfigured MLflow fail closed with sanitized diagnostics and no partial/stale tracked run presented as complete.
- [ ] **AC-08** — Identical declared inputs/parameters/seed produce identical metrics, verdicts, and substantive report content whether tracked or untracked.
- [ ] **AC-09** — DVC is not initialized, configured, or executed and DVC scaffolding is unchanged.
- [ ] **AC-10** — MLflow is confined to ML/development tooling; no runtime API/worker/schema/signals/DB/job/external-service changes or secrets exposure occur, and local stores remain Git-ignored.
- [ ] **AC-11** — No existing `004` behavior, baseline, persistence, API, dataset, KPI/SLA/analytics/report, or ingestion behavior regresses; quality gates and dependency-scope checks pass.

---

## 8. Definition of Done, dependencies, and approval

### Definition of Done

1. This specification is approved by the project owner.
2. Plan and tasks are approved and explicit implementation authorization is issued.
3. Every acceptance criterion has observable test or execution evidence, including activation/closure states, tracked-run content, failure behavior, parity, and no-side-effect boundary checks.
4. Relevant quality gates pass and no prior behavior regresses.
5. Limitations (local-only store, synthetic data, DVC deferred), skips, and residual risks are reported.

### Dependencies

- **Requires:** `004-ml-evaluation` activated for at least one D-04-approved use case; approved `004` spec/plan/tasks; `004` evaluation implementation and report; D-05/D-05.1 and D-06 approvals; committed synthetic dataset/manifest (`001`) and deterministic baseline capability (`002`) for actual numeric runs.
- **Plan alignment:** Before implementation, the approved `004` plan/tasks are amended so `params.yaml` is the canonical hyperparameter source and `004` configuration holds only non-hyperparameter settings. No `004` implementation exists yet.
- **Boundary with `004`:** `004` owns evaluation logic, metrics, verdicts, and report content; `005` owns the `params.yaml` contract/population and MLflow tracking integration.
- **Deferred:** DVC and remote dataset versioning remain deferred until real production data requires them (D-06).

### Resolved clarifications (2026-12-15)

| Point | Decision |
|---|---|
| Activation | Only when `004` evaluates at least one D-04-approved use case; deterministic-only closure means no `005` changes |
| MLflow backend | Local file-backed tracking/artifact store, no tracking server or external service |
| Tracked content | Parameters, metrics/verdicts, provenance, and report artifact; no model binaries or Model Registry |
| `params.yaml` boundary | `params.yaml` is canonical hyperparameter source per D-05.1/D-06; amend `004` plan/tasks so config holds non-hyperparameter settings only |
| Tracking integration | Opt-in tracked mode for `004` evaluation; default remains MLflow-free; tracked run fails closed on incomplete logging |

### Approval

**Feature spec:** Approved — 2026-12-15 by the project owner.  
**Feature plan and tasks:** Approved — 2026-12-15 by the project owner.  
**Implementation authorization:** Not granted.
