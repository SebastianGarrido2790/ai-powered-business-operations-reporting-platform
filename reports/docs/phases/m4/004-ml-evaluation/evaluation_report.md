# 004 — ML Candidate Evaluation Report

**Feature:** M4 Stage 4 — `004-ml-evaluation`
**Governing decisions:** M4-D04 recorded human gate; M4-D05 improvement threshold; M4-D06 boundary with `005`.

> **Synthetic-data limitation.** This evaluation uses only the committed synthetic dataset and its manifest labels. Distributions and separation are synthetic and do not transfer to production supplier behaviour.

> **No operational integration.** No ML signals, inference path, schema, API, worker, job, or automated business action is introduced. The deterministic baseline remains the operational output; clearing a synthetic-data threshold is not evidence of production performance and does not authorize integration.

## Gate decision

- **D-04 record present:** yes
- **Approval reference:** owner-decision-2026-12-17-d04
- **Approval date:** 2026-12-17
- **Approved use cases:** `price_deviation`, `lead_time`, `response_time`

## Run provenance

| Field | Value |
|---|---|
| Dataset id | `synthetic-m4-reference` |
| Manifest parameters hash | `sha256:8fe19f9483bc101b45066011756619c0ab8c2cca1c44e05ccbb980b45174ef50` |
| Evaluation version | `1.0.0` |
| Feature contract version | `1.0.0` |
| Random seed | `20261217` |
| Baseline detection version | `1.0.0+1.0.0+fd5909d02ee7` |
| Candidate model | `isolation_forest` |
| Candidate hyperparameters | `isolation_forest.n_estimators=100`, `isolation_forest.contamination=auto` |

## Per-use-case results

### `price_deviation`

- **Gate status:** APPROVED
- **Outcome:** `DOES_NOT_CLEAR_THRESHOLD`
- **Evaluated periods:** 2026-06-01 to 2026-11-01 (6 months)
- **Matched set:** 67
- **Exclusions:** `INSUFFICIENT_DATA` = 0; ineligible/unmeasurable/unlinked = 221
- **Threshold comparison:** precision ≥ baseline: fail; recall ≥ baseline: pass; F1 uplift ≥ 0.05 (5 pp): fail (uplift: -0.4135)
- **Baseline (deterministic):** TP=7, FP=0, FN=2, TN=58; precision=1.0000, recall=0.7778, F1=0.8750
- **Candidate (`isolation_forest`):** TP=9, FP=21, FN=0, TN=37; precision=0.3000, recall=1.0000, F1=0.4615
- **Provenance:** dataset `synthetic-m4-reference`; manifest `sha256:8fe19f9483bc101b45066011756619c0ab8c2cca1c44e05ccbb980b45174ef50`; evaluation `1.0.0`; feature contract `1.0.0`; seed `20261217`; baseline `1.0.0+1.0.0+fd5909d02ee7`; candidate hyperparameters `n_estimators=100`, `contamination=auto`

### `lead_time`

- **Gate status:** APPROVED
- **Outcome:** `DOES_NOT_CLEAR_THRESHOLD`
- **Evaluated periods:** 2026-06-01 to 2026-11-01 (6 months)
- **Matched set:** 141
- **Exclusions:** `INSUFFICIENT_DATA` = 0; ineligible/unmeasurable/unlinked = 39
- **Threshold comparison:** precision ≥ baseline: fail; recall ≥ baseline: pass; F1 uplift ≥ 0.05 (5 pp): fail (uplift: -0.1738)
- **Baseline (deterministic):** TP=6, FP=1, FN=7, TN=127; precision=0.8571, recall=0.4615, F1=0.6000
- **Candidate (`isolation_forest`):** TP=13, FP=35, FN=0, TN=93; precision=0.2708, recall=1.0000, F1=0.4262
- **Provenance:** dataset `synthetic-m4-reference`; manifest `sha256:8fe19f9483bc101b45066011756619c0ab8c2cca1c44e05ccbb980b45174ef50`; evaluation `1.0.0`; feature contract `1.0.0`; seed `20261217`; baseline `1.0.0+1.0.0+fd5909d02ee7`; candidate hyperparameters `n_estimators=100`, `contamination=auto`

### `response_time`

- **Gate status:** APPROVED
- **Outcome:** `DOES_NOT_CLEAR_THRESHOLD`
- **Evaluated periods:** 2026-06-01 to 2026-11-01 (6 months)
- **Matched set:** 194
- **Exclusions:** `INSUFFICIENT_DATA` = 0; ineligible/unmeasurable/unlinked = 0
- **Threshold comparison:** precision ≥ baseline: fail; recall ≥ baseline: pass; F1 uplift ≥ 0.05 (5 pp): fail (uplift: -0.2992)
- **Baseline (deterministic):** TP=10, FP=0, FN=7, TN=177; precision=1.0000, recall=0.5882, F1=0.7407
- **Candidate (`isolation_forest`):** TP=17, FP=43, FN=0, TN=134; precision=0.2833, recall=1.0000, F1=0.4416
- **Provenance:** dataset `synthetic-m4-reference`; manifest `sha256:8fe19f9483bc101b45066011756619c0ab8c2cca1c44e05ccbb980b45174ef50`; evaluation `1.0.0`; feature contract `1.0.0`; seed `20261217`; baseline `1.0.0+1.0.0+fd5909d02ee7`; candidate hyperparameters `n_estimators=100`, `contamination=auto`

## Limitations and residual risks

- Synthetic reference data only; absolute detection performance does not establish production performance.
- Metrics are deterministic point estimates on the matched labelled synthetic set; no confidence interval is reported.
- Candidate model hyperparameters are read read-only from canonical `params.yaml`; evaluation labels were used only for scoring and never for fitting or feature construction.
- `CLEARS_THRESHOLD` means only that a separate human decision may consider the candidate for integration; it does not activate ML.
- MLflow/DVC tooling and operational integration are outside this feature boundary.
