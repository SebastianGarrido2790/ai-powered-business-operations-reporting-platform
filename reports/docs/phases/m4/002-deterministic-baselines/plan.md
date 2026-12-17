# 002 — Deterministic Anomaly Baselines: Plan

**Status:** Approved — feature plan approved by the project owner 2026-12-14; implemented for M4 Stage 2 on 2026-12-16  
**Parent:** [`spec.md`](spec.md) (approved 2026-12-14)  
**Phase stage:** Stage 1 per [`../implementation_plan.md`](../implementation_plan.md) §7  
**Governing decisions:** M4-D02, D-02.1 (approved — Batch 1); M4-D03 (downstream contract)  
**Governing requirements:** PRD MVP-12, FR-EXC-04, §7.5; ADR-009; INV-003, INV-010, INV-014  
**Governing invariants:** INV-003, INV-010, INV-014

---

## 1. Implementation Approach

### 1.1 Change map

| Area | Artifact | Change |
|---|---|---|
| Threshold catalog | `config/anomaly_thresholds.yaml` (new) | Declarative entries for the three use cases; N=2.5, minimum samples=20, fallback `category_then_insufficient` |
| Config loader | `src/app/modules/sourcing/config/anomaly_thresholds.py` (new) | Immutable, atomic catalog validation with catalog hash and version identity |
| Domain types | `src/app/modules/sourcing/anomaly/types.py` (new) | Enums and frozen observation/result/evidence records |
| Measures | `src/app/modules/sourcing/anomaly/metrics.py` (new) | Pure eligibility and metric functions for the three use cases |
| Baseline | `src/app/modules/sourcing/anomaly/baseline.py` (new) | Calendar-window selection, supplier/category resolution, mean and sample SD |
| Classification | `src/app/modules/sourcing/anomaly/classifier.py` (new) | Threshold, direction, severity, and zero-SD rules |
| Engine facade | `src/app/modules/sourcing/anomaly/engine.py` (new) | Single in-memory entry point combining measures, baseline, classification, evidence, and stable ordering |
| Package export | `src/app/modules/sourcing/anomaly/__init__.py` (new) | Public exports only |
| Unit tests | `tests/test_sourcing_anomaly_config.py`, `tests/test_sourcing_anomaly_metrics.py`, `tests/test_sourcing_anomaly_engine.py` (new) | Config, measure, fallback, threshold, severity, zero-SD, determinism, and traceability coverage |
| Evidence | `reports/docs/phases/m4/verification/002_deterministic_baselines_verification.md` (new) | Commands, results, skips, residual risks |

**No changes to** existing modules, routes, permissions, schemas, migrations, KPI/SLA/analytics code, module registration, or startup health. The feature is a pure Sourcing-domain capability consumed by `003`.

### 1.2 Component responsibilities

| Component | Responsibility | Must not do |
|---|---|---|
| Catalog loader | Parse and validate the whole catalog; expose immutable values, hash, and version | Invent defaults, partially apply config, include paths/raw values in diagnostics |
| Measures | Validate required inputs and compute one metric per eligible observation | Guess values, convert currency, classify |
| Baseline | Select trailing 12 calendar months, resolve supplier → category, compute mean and sample SD | Use the detection month, fall back globally, classify |
| Classifier | Apply direction, strict threshold, severity bands, zero-SD rule | Read config files, persist, mutate inputs |
| Engine | Validate use case/period, orchestrate pure functions, assemble ordered results and evidence | Touch database/network/clock, write storage, schedule work |

### 1.3 Catalog contract

`config/anomaly_thresholds.yaml` follows the declarative pattern of `config/sourcing/slas.yaml`; the path is fixed by approved D-02:

```yaml
version: 1
catalog_version: "1.0.0"
thresholds:
  - use_case: price_deviation
    multiplier: "2.5"
    minimum_samples: 20
    fallback: category_then_insufficient
  - use_case: lead_time
    multiplier: "2.5"
    minimum_samples: 20
    fallback: category_then_insufficient
  - use_case: response_time
    multiplier: "2.5"
    minimum_samples: 20
    fallback: category_then_insufficient
```

- `multiplier` is a positive decimal **string** parsed to `Decimal` (no floats or booleans).
- `minimum_samples` is a positive integer (no booleans or floats).
- Exactly one entry per use case is required; missing, duplicate, unknown, or malformed entries reject the entire file atomically.
- The loader raises `AnomalyThresholdConfigError` with a stable code and sanitized message (no file paths, raw values, or stack traces).
- `catalog_hash` is SHA-256 over canonical JSON of the normalized entries; `detection_version` is formatted from the rules version, `catalog_version`, and a hash prefix so any rule or threshold change produces a new version.

### 1.4 Input and result contract

- Three immutable observation records share `entity_id`, `supplier_id`, optional `category`, and an event date; each carries only its use-case inputs:
  - `PriceObservation`: PO ordered date, PO amount, quote amount, currency.
  - `LeadTimeObservation`: committed delivery date and actual delivery date (event date = actual delivery date).
  - `ResponseTimeObservation`: requested date and quoted date (event date = quoted date).
- The caller (`003` in future) supplies observations that already satisfy link/reconciliation eligibility; `002` still enforces missing metric inputs, same-currency amounts, and non-zero quote amount.
- Immutable result fields: use case, entity type/id, supplier id, detection period start/end, classification, severity, baseline basis (`supplier`/`category`/absent), baseline value, deviation value, baseline sample count, evidence, detection method (`deterministic`), detection version.
- Evidence carries window start/end, applied multiplier, resolved sample count, supplier/category sample counts, mean, sample standard deviation, and standardized deviation where computable.
- For a resolved baseline, `baseline_value` is the mean and `deviation_value` is `observed − mean` in metric units. When no baseline resolves, both are absent. All decimals are `Decimal`; intermediate calculations use explicit precision and deterministic rounding.

### 1.5 Engine flow (pseudocode)

```text
classify(use_case, detection_month, observations, catalog):
    config = catalog.require(use_case)            # reject unsupported use case
    eligible = [o for o in observations if measure(o) is not None]
    candidates = [o for o in eligible if month(o.event_date) == detection_month]
    window = trailing_12_months_before(detection_month)
    history = [o for o in eligible if o.event_date in window]

    for candidate in sorted(candidates, key=entity_id):
        supp = metric_values(history for candidate.supplier_id)
        if len(supp) >= config.minimum_samples:
            sample = supp; basis = SUPPLIER
        elif candidate.category and len(category_values) >= config.minimum_samples:
            sample = category_values; basis = CATEGORY
        else:
            emit INSUFFICIENT_DATA, severity NONE, no baseline
            continue

        mean = sum(sample) / len(sample)
        sd = sqrt(sum((x - mean)^2) / (len(sample) - 1))
        delta = value - mean
        if sd == 0:
            emit NORMAL if delta == 0 else INSUFFICIENT_DATA (severity NONE)
            continue

        z = delta / sd
        magnitude = abs(z) if use_case == price_deviation else z
        if magnitude > N:
            severity = LOW if magnitude <= 1.5N else MEDIUM if magnitude <= 2N else HIGH
            emit ANOMALY
        else:
            emit NORMAL, severity NONE
```

- Detection month is a calendar month; window example: June 2026 → 2025-06-01 through 2026-05-31 inclusive.
- Exclusion of ineligible records happens before both baseline and candidate selection.
- Output is deterministically ordered and contains no database IDs beyond the supplied references.

### 1.6 Configuration and domain boundaries

- All logic lives in the Sourcing module; no Platform Core changes (INV-003).
- The loader and engine are pure/in-memory; no migration, storage, worker handler, route, permission, runtime log/metric, or clock dependency (INV-010).
- Threshold values remain external Sourcing-owned configuration (PRD FR-EXC-04).
- `003` owns extraction from curated data, persistence, job execution, idempotency, view, and API. `002` documents the result fields it expects those layers to map to D-03.

### 1.7 Failure behavior

| Failure | Behavior |
|---|---|
| Missing/duplicate/invalid catalog entry or unsupported fallback | Reject whole catalog with sanitized error; no classification |
| Unsupported use case or invalid detection period | Explicit error; no partial result |
| Missing metric input, zero quote amount, currency mismatch | Observation excluded from baseline and candidates; never classified |
| Supplier and category both below minimum samples, or missing category | `INSUFFICIENT_DATA`, severity `NONE`, no baseline values |
| Zero SD with differing value | `INSUFFICIENT_DATA`, severity `NONE`; baseline values/evidence retained |
| Zero SD with equal value | `NORMAL`, severity `NONE` |

### 1.8 Test strategy

| Test file | Coverage |
|---|---|
| `tests/test_sourcing_anomaly_config.py` | Shipped catalog loads (2.5 / 20 / fallback); missing/duplicate/unknown/malformed entries reject; invalid types/fallback/version; hash and detection version change when thresholds change; diagnostics are sanitized |
| `tests/test_sourcing_anomaly_metrics.py` | Price variance, delay days (negative/zero/positive), response days; missing fields, zero quote amount, currency mismatch excluded |
| `tests/test_sourcing_anomaly_engine.py` | 12-month window boundaries and detection-month exclusion; supplier baseline; category fallback; missing category and both-thin abstention; price two-sided vs upper-tail; strict threshold equality; severity boundaries 1.5N/2N; zero-SD rules; result fields/evidence/version; stable ordering; identical repeated calls; no persistence/clock behavior |

All tests are unit-level, standard-library plus existing pytest/pydantic tooling, no database or network. `001` synthetic fixtures can be added later when available; focused fixtures keep `002` independently implementable.

### 1.9 Security and observability

- **Security/trust boundary:** config is trusted local configuration but still strictly validated; failures use stable codes and sanitized messages; no secrets, raw values, or paths in errors; input objects and catalog are immutable (INV-010/INV-014).
- **Observability:** no runtime telemetry is added. Auditability comes from the result's detection method/version, catalog hash/version, applied multiplier, sample counts, window, and baseline evidence; catalog failures are explicit and fail closed.

### 1.10 Verification, rollback, and handoff

- Gates: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy src tests`, `uv run pytest tests/test_sourcing_anomaly_*.py`, then full `uv run pytest`. Record results in `reports/docs/phases/m4/verification/002_deterministic_baselines_verification.md`.
- **Rollback:** delete the new catalog, anomaly/config modules, tests, and verification record. No migration or persisted data exists to reverse.
- **Handoff:** `003` extracts eligible curated observations, invokes the engine per use case/month, persists results with the supplied method/version/evidence, and implements the job/idempotency/API. `004` uses these outputs as the deterministic comparison baseline.

---

## 2. Resolved Plan Questions

| Question | Decision |
|---|---|
| Where does the catalog live? | `config/anomaly_thresholds.yaml` as fixed by approved D-02; loader in Sourcing config package |
| Single entry point or per-use-case API? | One pure facade accepting typed observation records plus use case/month/catalog |
| How is detection month passed? | Explicit calendar-month value; event dates derive membership; no wall clock |
| Statistical detail | Sample SD (n − 1), explicit Decimal precision, strict `>` comparison, deterministic rounding |
| How is result contract kept compatible with D-03? | Fields mirror D-03 signal attributes; `003` owns mapping, persistence, nullability, and job wiring |
| Does this feature integrate into module startup/health? | No; pure capability and standalone config loader; `003` wires it into execution |
| Does it require `001` to be implemented first? | No for implementation; focused fixtures test behavior; labelled dataset can be added later |

---

## 3. Implementation Constraints

1. No migration, ORM, route, permission, module-manifest, worker handler, KPI, SLA, analytics, or report change.
2. No new dependency; standard library plus existing Pydantic/PyYAML/test tooling.
3. No database, network, filesystem write, wall-clock, or randomness in classification.
4. No float arithmetic for thresholds or metrics; no silent defaults in the catalog loader.
5. No global fallback; no classification of ineligible records.
6. No secrets or raw config values in diagnostics.
7. Result fields remain business-level; no ML internals, exception-workflow fields, or suppression state.

---

## 4. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Decimal rounding near threshold boundaries changes verdict | Compute with explicit precision, test exact equality and near-boundary cases; classify on unquantized values and publish deterministic rounded values |
| Calendar-month window off-by-one or leap-year error | Dedicated window helper tested across month ends, year boundaries, and February |
| Catalog drift between original and existing config layout | Path follows D-02; loader validates whole file and exposes hash/version in every result |
| Wrong eligibility duplicated from KPI rules | Keep eligibility input semantics referenced in spec; `002` enforces only metric-level inputs; `003` owns curated-row eligibility extraction |
| `003` schema mismatch with result fields | Result contract explicitly maps D-03 fields; test field preservation and version/evidence presence |
| Silent fallback masks thin data | Supplier/category sample counts and basis are always exposed; both-thin returns `INSUFFICIENT_DATA` |

---

## 5. Approval

**Feature spec:** Approved — 2026-12-14 by the project owner.  
**Feature plan:** Approved — 2026-12-14 by the project owner.  
**Feature tasks:** Approved — 2026-12-14 by the project owner; see [`tasks.md`](tasks.md).  
**Implementation authorization:** Granted 2026-12-16; implemented in M4 Stage 2 on 2026-12-16 (see `execution_plan.md` Stage 2 gate).
