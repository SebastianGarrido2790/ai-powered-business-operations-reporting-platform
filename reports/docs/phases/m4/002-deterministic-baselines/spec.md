# 002 — Deterministic Anomaly Baselines

**Phase:** M4 — Predictive Analytics & Anomaly Detection  
**Status:** Approved — feature specification approved by the project owner 2026-12-14; implemented for M4 Stage 2 on 2026-12-16  
**Parent decision record:** [`../implementation_plan.md`](../implementation_plan.md)  
**Governing decisions:** D-02 and D-02.1 (approved — Batch 1); D-03 (approved — Batch 1) defines the downstream signal contract  
**Governing requirements:** PRD MVP-12, PRD FR-EXC-04, PRD §7.5; ADR-009; INV-003, INV-010, INV-014  
**Execution stage:** Stage 1 per implementation plan §7  
**Decision status affecting this spec:** D-02/D-02.1 are approved. This feature does not persist results and does not approve ML.

---

## 1. Purpose, context, and expected outcome

The M3 KPI engine computes aggregated measures for delivery delay, quote response time, and quote-to-PO price variance, but it does not classify individual events. M4 needs an authoritative deterministic baseline that classifies individual eligible events as anomalous or normal, or abstains when the data does not support a deterministic classification.

**Expected outcome:** a deterministic classification capability that, given eligible historical records and a classification month, evaluates each candidate record for the three accepted use cases and returns a business-level result with classification, severity, deviation, baseline basis, and traceability inputs. It owns no storage, scheduling, API, or presentation; those belong to `003-anomaly-persistence`.

**Requirements addressed:** PRD MVP-12, PRD FR-EXC-04, Roadmap §3 M4 deterministic baseline, M4-D02/D-02.1.

---

## 2. Scope

### Included

- Baseline computation and classification for price deviation, delivery lead-time deviation, and supplier response-time deviation.
- Trailing 12-calendar-month supplier baseline with category fallback and `INSUFFICIENT_DATA` abstention.
- Configurable per-use-case anomaly multiplier and minimum sample threshold.
- Severity assignment and deterministic, traceable classification results.
- Validation of threshold configuration and failure behavior.

### Excluded

- Persisting signals, schema migrations, views, API routes, worker jobs, or scheduling — owned by `003-anomaly-persistence`.
- ML models, model evaluation, Isolation Forest, or experiment tracking — owned by `004-ml-evaluation` and gated by D-04/D-05.
- Automatic threshold tuning, optimization, or learning from labels.
- Changes to KPI formulas, SLA rules, analytics refresh, curated identity, or ingestion.
- Exception workflow, notifications, suppression, or human review states (M5/M6 scope).

---

## 3. Functional requirements

Requirements are verifiable and traceable by ID.

### Use-case measures and eligibility

- **FR-BL-01** — The feature shall support exactly the use cases `price_deviation`, `lead_time`, and `response_time`, with the eligible record and metric defined in §4.1.
- **FR-BL-02** — The feature shall exclude any record lacking a required input from both baseline samples and classification, and shall not classify it as normal or anomalous.
- **FR-BL-03** — The feature shall compute measures deterministically from the same business inputs used by the existing M3 KPI measures, without currency conversion, unit inference, or fabricated defaults.

### Baseline resolution and classification

- **FR-BL-04** — For each candidate record, the feature shall classify against the trailing 12 calendar months immediately preceding the candidate's calendar-month detection period, excluding the detection period itself.
- **FR-BL-05** — The feature shall use the supplier baseline when the supplier has at least the configured minimum sample count for that use case in the baseline window.
- **FR-BL-06** — When the supplier is below the minimum sample count, the feature shall use the category baseline if the supplier's category has at least the minimum sample count; otherwise it shall return `INSUFFICIENT_DATA`.
- **FR-BL-07** — Where a category is missing or unusable, the supplier shall not fall back to an invented category; the result shall be `INSUFFICIENT_DATA` when the supplier baseline is also insufficient.
- **FR-BL-08** — The feature shall compute the baseline mean and sample standard deviation (n − 1) over the resolved baseline sample.
- **FR-BL-09** — The feature shall classify a record as `ANOMALY` only when its standardized deviation exceeds the configured multiplier: absolute deviation above the multiplier for `price_deviation` (two-sided), and positive deviation above the multiplier for `lead_time` and `response_time` (late/slow upper tail only).
- **FR-BL-10** — Values at or below the threshold shall be `NORMAL`, including a value exactly equal to the threshold.
- **FR-BL-11** — When the baseline standard deviation is zero: a value equal to the baseline mean shall be `NORMAL`; a differing value shall be `INSUFFICIENT_DATA` with no invented severity.
- **FR-BL-12** — For an `ANOMALY`, severity shall derive from the magnitude relative to the configured multiplier N: `LOW` above N up to and including 1.5N, `MEDIUM` above 1.5N up to and including 2N, and `HIGH` above 2N. `NORMAL` and `INSUFFICIENT_DATA` shall have severity `NONE`.

### Result contract

- **FR-BL-13** — Each classification result shall carry: use case, entity type and entity reference, supplier reference, detection period, classification, severity, baseline basis (`supplier`, `category`, or none), baseline value, deviation value, baseline sample count, and method/version identifiers.
- **FR-BL-14** — When a baseline was resolved, `baseline_value` shall be the baseline mean and `deviation_value` shall be the signed difference between the observed value and the baseline mean, in the metric's own unit. When no baseline was resolved, both shall be absent.
- **FR-BL-15** — Each result shall expose enough baseline evidence — window, sample count, mean, standard deviation, multiplier, and standardized deviation where computable — for downstream persistence and audit without recomputation.
- **FR-BL-16** — The feature shall identify its detection method as deterministic and expose a detection version that changes whenever classification rules or shipped threshold values change.

### Threshold configuration

- **FR-BL-17** — The feature shall load thresholds from an external, versioned Sourcing-owned catalog following the existing declarative catalog pattern, with one entry per use case supplying the anomaly multiplier, minimum sample threshold, and fallback behavior.
- **FR-BL-18** — The shipped catalog shall cover all three use cases with a positive multiplier (initial value 2.5) and a positive integer minimum sample threshold (initial value 20), and fallback behavior `category_then_insufficient`.
- **FR-BL-19** — The feature shall reject the catalog atomically when a use case is missing or duplicated, a value is invalid, or the fallback behavior is unsupported, and shall fail closed without classifying or silently substituting defaults.
- **FR-BL-20** — Changing catalog values shall take effect through configuration without a code change, and every classification shall record the catalog values actually applied.
- **FR-BL-21** — The feature shall evaluate thresholds against the baseline and candidate data it is given, shall not read wall-clock time, mutate operational state, or write results to storage in this feature.

---

## 4. Classification contract

### 4.1 Use-case measures

| Use case | Eligible record | Metric | Direction |
|---|---|---|---|
| `price_deviation` | Purchase order with one linked eligible quote in the same currency, with both amounts present and quote amount non-zero | `(PO amount − quote amount) / quote amount` | Two-sided |
| `lead_time` | Delivery with committed delivery date and actual delivery date | Delivery delay days: actual date − committed date (negative/zero allowed) | Upper tail only |
| `response_time` | Quote linked to an eligible requisition, with requested date and quoted date | Response days: quoted date − requested date | Upper tail only |

Eligibility follows the existing M3 KPI input rules for confirmed links and validation/reconciliation status; a zero quote amount makes the price metric unmeasurable and therefore ineligible.

### 4.2 Classification rules

For score `z = (value − mean) / SD`:

- `price_deviation`: anomalous when `|z| > N`; magnitude is `|z|`.
- `lead_time` and `response_time`: anomalous when `z > N`; magnitude is `z`.
- Severity is `LOW` when `N < magnitude ≤ 1.5N`, `MEDIUM` when `1.5N < magnitude ≤ 2N`, `HIGH` when `magnitude > 2N`.
- Otherwise `NORMAL` with severity `NONE`, or `INSUFFICIENT_DATA` with severity `NONE` when no sufficient baseline exists or SD is zero on a differing value.

### 4.3 Baseline window and fallback

The detection period is a calendar month supplied with the candidate records. The baseline window is the 12 calendar months immediately before it. Only eligible baseline records for the same use case and supplier (or category on fallback) contribute. Supplier history is preferred; category fallback applies only below the minimum sample count. No global fallback is used and no result is fabricated for missing data.

---

## 5. Edge cases and failure behavior

- No eligible baseline records, or fewer than the minimum sample count at both supplier and category level → `INSUFFICIENT_DATA`, severity `NONE`.
- Baseline SD of zero → equal value is `NORMAL`; differing value is `INSUFFICIENT_DATA`.
- Missing category on a thin supplier → no category fallback; `INSUFFICIENT_DATA`.
- Value exactly at threshold `N`, `1.5N`, or `2N` → `NORMAL` at `N`; at `1.5N` remains `LOW`; at `2N` remains `MEDIUM`.
- Records with missing dates, amounts, or quote amounts → excluded, never classified.
- Early delivery or fast response → included in baseline and classified `NORMAL` when not above the upper threshold.
- Invalid or incomplete threshold catalog → load fails with a clear non-secret diagnostic; no partial catalog is applied.
- Unsupported use case or malformed candidate record → rejected with an explicit error rather than silently skipped into a classification.

---

## 6. Non-functional requirements

- **Determinism:** identical inputs, configuration, and records produce identical results; no wall-clock, randomness, network, or environment-dependent behavior (INV-010).
- **Traceability:** every result is reproducible from its recorded inputs, baseline evidence, and catalog values (INV-014).
- **Boundaries:** all logic belongs to the Sourcing domain; no Platform Core business rules and no write to authoritative or analytical tables (INV-003, INV-006).
- **Configurability:** thresholds are externally governed and validated, not embedded as code constants (PRD FR-EXC-04).
- **Security:** no secrets or credentials in configuration, results, or diagnostics.
- **Maintainability:** rules are pure and independently testable against labelled and edge-case fixtures; no new runtime dependency is required.

---

## 7. Constraints and acceptance criteria

### Constraints

- **M4-D02 / D-02.1 (approved):** statistics-based trailing 12-month baseline; configurable multiplier; per-supplier with category fallback and `INSUFFICIENT_DATA`; Sourcing-owned catalog.
- **M4-D03 (approved):** downstream business-level signal fields and values remain compatible; persistence is `003`'s responsibility.
- **ADR-009 / INV-010:** authoritative classification is deterministic code, never ML or prompt output.
- **No schema, API, permission, KPI, SLA, analytics, report, or module-manifest change** in this feature.

### Acceptance criteria

- [ ] **AC-01** — All three use cases use the §4.1 eligibility and metric definitions; ineligible records are excluded.
- [ ] **AC-02** — Baselines use the trailing 12 calendar months before the detection month and exclude the detection month.
- [ ] **AC-03** — Supplier baseline is preferred; thin suppliers fall back to category; both thin yields `INSUFFICIENT_DATA`.
- [ ] **AC-04** — Price deviation is two-sided; lead-time and response-time deviations are upper-tail only; threshold equality is `NORMAL`.
- [ ] **AC-05** — Severity follows the N / 1.5N / 2N bands, with `NONE` for normal and insufficient data.
- [ ] **AC-06** — Zero-SD baselines follow the equal-value/abstain rule.
- [ ] **AC-07** — Results contain the required identifiers, classification, severity, baseline basis/value/deviation, sample count, evidence, and method/version.
- [ ] **AC-08** — Catalog load validates all three use cases and fails closed on missing or invalid entries; shipped values are N=2.5 and minimum sample 20.
- [ ] **AC-09** — Configuration changes take effect without code change and are recorded in results.
- [ ] **AC-10** — Identical inputs produce identical results with no storage, clock, network, or randomness dependency.
- [ ] **AC-11** — Lint, format, type-check, and test gates pass; no unrelated behavior changes.

---

## 8. Definition of Done, dependencies, and approval

### Definition of Done

1. This specification is approved by the project owner.
2. Plan and tasks are approved and explicit implementation authorization is issued.
3. Every acceptance criterion has observable test or execution evidence.
4. No prior-phase test regresses; relevant quality gates pass.
5. Residual risks and limitations are reported.

### Dependencies

- **Requires:** M3 KPI input/eligibility semantics; D-02/D-02.1 approved; `001-data-foundation` supplies labelled synthetic fixtures (implementation may use focused test fixtures until `001` implementation lands).
- **Consumed by:** `003-anomaly-persistence` (classification result contract), `004-ml-evaluation` (deterministic baseline comparison).

### Approval

**Feature spec:** Approved — 2026-12-14 by the project owner.  
**Feature plan and tasks:** Approved — 2026-12-14 by the project owner; see [`plan.md`](plan.md) and [`tasks.md`](tasks.md).  
**Implementation authorization:** Granted 2026-12-16; implemented in M4 Stage 2 on 2026-12-16 (see `execution_plan.md` Stage 2 gate).
