# 002 — Deterministic Anomaly Baselines: Tasks

**Status:** Approved — feature tasks approved by the project owner 2026-12-14; implemented for M4 Stage 2 on 2026-12-16  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-14) · [`plan.md`](plan.md)  
**Phase stage:** Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D02, D-02.1; D-03 as downstream contract

---

## Prerequisites and Ordering

- Spec approved 2026-12-14.
- Plan approved and explicit execution authorization issued before implementation starts.
- `002` is independently implementable with focused fixtures; `001` is not a code prerequisite.
- Dependency spine: `1.1 → 1.2 → 1.3 → 1.4`; `1.1 → 2.1 → 2.2`; `1.1 → 2.3 → 2.4`; `1.4, 2.1, 2.3, 2.4 → 2.5 → 2.6 / 2.7 / 2.8 → 3.1 → 3.2 → 3.3 → 3.4`.
- Tasks may not introduce storage, routes, migrations, worker handlers, startup wiring, or new dependencies.

---

## Phase 1 — Configuration and Domain Types

### Task 1.1 — Define anomaly domain types
- **Objective:** Establish immutable enums and records for use cases, classifications, severities, baseline basis, observations, results, and evidence.
- **Covers:** FR-BL-01, FR-BL-13–16; AC-01, AC-07.
- **Scope:** Add `UseCase`, `Classification`, `Severity`, `BaselineBasis`, typed observation records, `BaselineEvidence`, and `ClassificationResult`; no logic.
- **Files:** `src/app/modules/sourcing/anomaly/types.py`, `src/app/modules/sourcing/anomaly/__init__.py`.
- **Depends on:** none.
- **Done when:** Types are frozen, typed, importable, and reflect all result fields and evidence in plan §1.4.
- **Validation:** Import/type-check; a small construction test in later tasks.

### Task 1.2 — Add the threshold catalog
- **Objective:** Add the external Sourcing-owned threshold configuration for all three use cases.
- **Covers:** FR-BL-17, FR-BL-18; AC-08.
- **Scope:** Create `config/anomaly_thresholds.yaml` with version 1, catalog version, and one entry per use case: multiplier `"2.5"`, minimum samples `20`, fallback `category_then_insufficient`.
- **Files:** `config/anomaly_thresholds.yaml`.
- **Depends on:** 1.1.
- **Done when:** The file contains exactly three valid use-case entries and no secrets or unrelated config.
- **Validation:** Inspect against plan §1.3 schema.

### Task 1.3 — Implement atomic catalog loader
- **Objective:** Validate the whole catalog and expose immutable rules, hash, and detection version.
- **Covers:** FR-BL-17, FR-BL-19, FR-BL-20; AC-08, AC-09.
- **Scope:** Parse YAML, require exact use-case coverage, positive decimal-string multipliers, positive integer sample counts, supported fallback, semver catalog version; compute catalog hash and deterministic detection version; raise sanitized `AnomalyThresholdConfigError`. No defaults or partial application.
- **Files:** `src/app/modules/sourcing/config/anomaly_thresholds.py`.
- **Depends on:** 1.2.
- **Done when:** Valid catalog loads; every malformed/missing/duplicate/unknown/unsupported case raises a stable sanitized error; catalog is immutable; hash/version change with threshold changes.
- **Validation:** Focused loader tests in Task 1.4.

### Task 1.4 — Test threshold configuration
- **Objective:** Lock catalog loading, validation, and version identity.
- **Covers:** FR-BL-17–20; AC-08, AC-09.
- **Scope:** Test shipped values, each rejection case, no partial catalog, duplicate use cases, float/bool/zero/negative values, version/hash sensitivity, and sanitized diagnostics (no paths or raw values).
- **Files:** `tests/test_sourcing_anomaly_config.py`.
- **Depends on:** 1.3.
- **Done when:** All config tests pass and cover failure and security diagnostics behavior.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_config.py`.

---

## Phase 2 — Measures, Baseline, and Classification Engine

### Task 2.1 — Implement use-case measures and eligibility
- **Objective:** Compute the three metrics deterministically from typed observations.
- **Covers:** FR-BL-01–03; AC-01.
- **Scope:** Price variance `(PO − quote) / quote` with same-currency and non-zero quote checks; delay days `delivered − committed` (negative/zero allowed); response days `quoted − requested`; exclude missing/invalid inputs.
- **Files:** `src/app/modules/sourcing/anomaly/metrics.py`.
- **Depends on:** 1.1.
- **Done when:** Each use case returns either a Decimal metric or an ineligible outcome; no defaults, conversion, or classification logic exists here.
- **Validation:** Focused metric tests in Task 2.2.

### Task 2.2 — Test use-case measures and eligibility
- **Objective:** Verify metric formulas and input exclusion.
- **Covers:** FR-BL-01–03; AC-01.
- **Scope:** Positive/negative price variances, early/on-time/late deliveries, fast/slow quotes, missing fields, zero quote amount, currency mismatch, and exact Decimal behavior.
- **Files:** `tests/test_sourcing_anomaly_metrics.py`.
- **Depends on:** 2.1.
- **Done when:** All measure tests pass and ineligible records never yield a metric.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_metrics.py`.

### Task 2.3 — Implement baseline window and resolution
- **Objective:** Select historical samples and resolve supplier vs category baseline statistics.
- **Covers:** FR-BL-04–08, FR-BL-14; AC-02, AC-03.
- **Scope:** Calendar-month trailing 12-month window excluding detection month; group by supplier/category; apply minimum sample count; compute mean and sample standard deviation (n − 1); report sample counts and basis; return unresolved when both thin or category absent. No global fallback.
- **Files:** `src/app/modules/sourcing/anomaly/baseline.py`.
- **Depends on:** 1.1.
- **Done when:** Window boundaries, fallback order, missing category, and both-thin cases behave per plan §1.5 with explicit Decimal precision.
- **Validation:** Baseline tests in Task 2.6.

### Task 2.4 — Implement classification and severity
- **Objective:** Apply threshold direction, strict boundaries, severity bands, and zero-SD rules.
- **Covers:** FR-BL-09–12; AC-04, AC-05, AC-06.
- **Scope:** Two-sided price vs upper-tail lead/response; strict `>` against N; LOW `≤1.5N`, MEDIUM `≤2N`, HIGH above `2N`; NONE for normal/insufficient; zero SD equal → NORMAL, differing → INSUFFICIENT_DATA.
- **Files:** `src/app/modules/sourcing/anomaly/classifier.py`.
- **Depends on:** 2.3.
- **Done when:** Pure classification function consumes resolved baseline stats and returns exact classification/severity per spec §4.2.
- **Validation:** Classification tests in Task 2.7.

### Task 2.5 — Implement engine facade and result assembly
- **Objective:** Provide one pure entry point that classifies a detection month with traceable results.
- **Covers:** FR-BL-13–16, FR-BL-20, FR-BL-21; AC-07, AC-09, AC-10.
- **Scope:** Accept use case, detection month, observations, and loaded catalog; validate use case/month; derive eligible candidates and history; invoke measures, baseline, classifier; assemble immutable results with evidence, method `deterministic`, and detection version; deterministic ordering; reject unsupported input explicitly; expose exports.
- **Files:** `src/app/modules/sourcing/anomaly/engine.py`, `src/app/modules/sourcing/anomaly/__init__.py`.
- **Depends on:** 1.4, 2.1, 2.3, 2.4.
- **Done when:** One call produces complete results for a month with no I/O, clock, persistence, or mutation; ineligible records are excluded; output order is stable.
- **Validation:** Engine tests in Tasks 2.6–2.8.

### Task 2.6 — Test window, baseline, and fallback behavior
- **Objective:** Verify calendar window and supplier → category → insufficient resolution.
- **Covers:** FR-BL-04–08, FR-BL-14; AC-02, AC-03.
- **Scope:** Window start/end across month ends, year boundaries, and February; detection month excluded; supplier preferred at threshold; category fallback below threshold; both thin; missing category; mean/SD/sample counts.
- **Files:** `tests/test_sourcing_anomaly_engine.py`.
- **Depends on:** 2.5.
- **Done when:** All window, fallback, and insufficient-data cases pass with exact evidence values.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_engine.py`.

### Task 2.7 — Test thresholds, severity, and zero-SD rules
- **Objective:** Lock classification boundaries and directionality.
- **Covers:** FR-BL-09–12; AC-04, AC-05, AC-06.
- **Scope:** Exact equality at N, 1.5N, 2N; just above/below each; two-sided price; upper-tail lead/response; early/fast normal; zero SD equal and differing; severity NONE cases.
- **Files:** `tests/test_sourcing_anomaly_engine.py`.
- **Depends on:** 2.5.
- **Done when:** Every boundary and rule in spec §4.2 has a passing assertion.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_engine.py`.

### Task 2.8 — Test traceability, determinism, and error behavior
- **Objective:** Prove result contract completeness, deterministic purity, and explicit errors.
- **Covers:** FR-BL-13–16, FR-BL-19, FR-BL-21; AC-07, AC-10.
- **Scope:** Assert all result/evidence fields, method/version present and catalog-change sensitive, stable ordering, identical repeated calls, no ineligible output, unsupported use case/invalid month errors, catalog failure fails closed; static check that anomaly modules do not import persistence/network/clock APIs or write files.
- **Files:** `tests/test_sourcing_anomaly_engine.py`.
- **Depends on:** 2.5.
- **Done when:** All traceability, determinism, purity, and error tests pass without database or network.
- **Validation:** `uv run pytest tests/test_sourcing_anomaly_engine.py`.

---

## Phase 3 — Verification and Scope Check

### Task 3.1 — Run static quality gates
- **Objective:** Verify format, lint, and strict typing.
- **Covers:** AC-11.
- **Scope:** `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`; no new suppressions.
- **Depends on:** 2.6, 2.7, 2.8.
- **Done when:** All static commands pass.
- **Validation:** Recorded command output.

### Task 3.2 — Run the test suite
- **Objective:** Confirm new tests and prior suites pass.
- **Covers:** AC-11.
- **Scope:** Run anomaly tests, then full `uv run pytest`; disclose any skipped or pre-existing failures.
- **Depends on:** 3.1.
- **Done when:** All tests pass or skips are explicitly explained.
- **Validation:** Recorded results.

### Task 3.3 — Verify scope and regression boundaries
- **Objective:** Prove the change matches the plan and no unrelated behavior changed.
- **Covers:** AC-11; spec constraints.
- **Scope:** Diff review confirms only the catalog, new config/anomaly modules, new tests, and verification record changed; no schema, API, permissions, KPI/SLA, analytics, report, module registration, or new dependency.
- **Depends on:** 3.2.
- **Done when:** Diff matches plan §1.1; no unintended files or secrets.
- **Validation:** `git status` and `git diff --stat` review.

### Task 3.4 — Write verification evidence record
- **Objective:** Capture reproducible evidence and residual risks for stage-gate review.
- **Covers:** AC-11; DoD items 3–5.
- **Scope:** Commands/results, catalog version/hash, tests covering each AC, skips, limitations (pure engine; `003` wiring pending), and rollback note.
- **Files:** `reports/docs/phases/m4/verification/002_deterministic_baselines_verification.md`.
- **Depends on:** 3.3.
- **Done when:** Record is complete, accurate, and links the approved spec/plan and catalog version.
- **Validation:** Review against spec §8 and plan §1.10.

---

## Acceptance Traceability

| Spec criterion | Tasks |
|---|---|
| AC-01 use-case measures and eligibility | 1.1, 2.1, 2.2 |
| AC-02 trailing 12-month window | 2.3, 2.6 |
| AC-03 supplier → category → insufficient | 2.3, 2.6 |
| AC-04 threshold direction and equality | 2.4, 2.7 |
| AC-05 severity bands and NONE | 2.4, 2.7 |
| AC-06 zero-SD rules | 2.4, 2.7 |
| AC-07 result contract and traceability | 1.1, 2.5, 2.8 |
| AC-08 catalog validation and shipped values | 1.2, 1.3, 1.4 |
| AC-09 config changes recorded in results | 1.3, 1.4, 2.5, 2.8 |
| AC-10 deterministic purity and ordering | 2.5, 2.8 |
| AC-11 quality gates and scope | 3.1–3.4 |

---

## Completion Evidence Checklist

- [ ] Shipped catalog loads with values 2.5 / 20 / `category_then_insufficient` for all three use cases.
- [ ] Invalid configuration fails atomically with sanitized diagnostics.
- [ ] Each metric, eligibility exclusion, window boundary, fallback path, threshold boundary, severity band, and zero-SD case is asserted.
- [ ] Results include all required fields, evidence, detection method/version, and stable ordering.
- [ ] Repeated calls are identical; anomaly modules have no storage/network/clock dependencies.
- [ ] Ruff, Mypy, and full Pytest results recorded; skips explicit.
- [ ] Diff matches plan change map; no unrelated changes or new dependency.
- [ ] Verification record links catalog version/hash and approved artifacts.

---

## Approval

**Tasks:** Approved — 2026-12-14 by the project owner.  
**Plan:** Approved — 2026-12-14 by the project owner.  
**Spec:** Approved — 2026-12-14.  
**Implementation authorization:** Granted 2026-12-16; implemented in M4 Stage 2 on 2026-12-16 (see `execution_plan.md` Stage 2 gate).
