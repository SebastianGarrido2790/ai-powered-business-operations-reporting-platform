# Data Suitability Assessment — M4 Synthetic Sourcing History

**Feature:** M4 Stage 1 — `001-data-foundation`
**Status:** Assessment complete 2026-12-16. Input to the D-04 human decision; it does not approve ML.
**Governing requirements:** PRD §8.4 (ML introduction gate); PRD NFR-DAT-05; Roadmap §3 M4; M4-D01/D-02.1; INV-010, INV-014.
**Dataset pin:** `synthetic_sourcing` manifest `parameters_hash = sha256:8fe19f9483bc101b45066011756619c0ab8c2cca1c44e05ccbb980b45174ef50`, seed `20261214`, cutoff `2026-11-30T23:59:00Z`.

> **Synthetic caveat.** This assessment describes a deliberately generated
> reference dataset, not real supplier history. It exists to exercise the
> detection infrastructure and the D-02.1 fallback / `INSUFFICIENT_DATA` paths,
> and to give the D-04 gate an auditable basis. Its distributions are simplified
> (fixed category price baselines, synthetic lead/response times, no genuine
> supplier behaviour), so absolute detection performance measured on it does not
> transfer to production data. The 12-month history requirement is applied to
> synthetic history.

## Dataset composition

| Entity | Records |
|---|---|
| supplier | 12 (5 COMPONENTS / 4 SERVICES / 3 LOGISTICS) |
| requisition | 430 |
| quote | 582 |
| purchase order | 430 |
| delivery | 448 |

18 consecutive months (2025-06 … 2026-11). Two currencies (USD dominant, EUR
minority) with no conversion. Every row carries `data_origin=synthetic` and the
`SYN-` supplier prefix. All five CSVs ingest through the existing connector path
with zero `ERROR` quarantine for expected-valid rows (see verification evidence).

Documented edge cases: thin suppliers `SYN-SUP-09`, `SYN-SUP-12`; inactive
supplier `SYN-SUP-05`; `SYN-SUP-08` has no quotes (so no eligible price/response
records); 22 missing committed/actual dates; 19 partial deliveries; cancelled PO
`SYN-PO-0007`; 45 unlinked requisitions/records.

## Cross-cutting limitations

- **Synthetic realism.** Category base prices and supplier response/lead
  behaviour are fixed parameters, not observed distributions. Separability is
  therefore optimistic relative to real data.
- **Quoted lead time is absent.** `quote.lead_time_days` is not ingested: the
  validator accepts only true integers for that canonical target and CSV cells
  are strings. Treated as `NULL`; M4 lead-time uses delivery dates instead
  (decision 2026-12-16, `plan.md` §1.5).
- **Small supplier population.** 12 suppliers, 2 of them intentionally thin;
  per-supplier conclusions are indicative only.
- **No seasonality, promotions, supplier onboarding/offboarding, or real
  currency exposure.** Mixed-currency amounts are preserved, never converted.

---

## 1. Price deviation

Eligible record: purchase order with a linked quote (quote amount, PO amount,
matching currency).

| D-04 question | Answer |
|---|---|
| **Data points** | 384 eligible of 429 candidate POs (89.5%). Per category: COMPONENTS 206 (137 in last 12 months), LOGISTICS 90 (60), SERVICES 88 (60). 11 of 12 suppliers contribute; `SYN-SUP-08` has none. |
| **Missing data** | 45/429 candidates (10.5%) lack a usable linked quote or matching currency; they are excluded, not classified. Remaining volume is sufficient to classify. |
| **Variance / separability** | Normal price ratio centres at 1.0005 with very low variation (CV 0.0083); labelled anomalies average 1.122. Separation ratio ≈ 14.6 — normal and anomalous spend are clearly distinguishable in business terms. |
| **Labelled anomaly rate** | 28/384 = 7.29%, within the D-04 5–10% expectation. Severity 6 HIGH / 14 MEDIUM / 8 LOW; magnitude 14 strong / 14 subtle. |

**Verdict: `PROCEED`.** Strong volume, low normal variation, clear separation, and
a representative anomaly rate. Thin suppliers and the 10.5% missing rate are
carried as caveats; `SYN-SUP-08` yields `INSUFFICIENT_DATA`, which is the
intended fallback behaviour rather than a defect.

---

## 2. Lead-time deviation

Eligible record: delivery with both committed delivery date and actual delivered
date.

| D-04 question | Answer |
|---|---|
| **Data points** | 426 eligible of 448 candidate deliveries (95.1%). Per category: COMPONENTS 205 (145 in last 12 months), SERVICES 130 (92), LOGISTICS 91 (63). All 12 suppliers contribute; thin suppliers have 5–6 each. |
| **Missing data** | 22/448 (4.9%) lack a committed or actual date and are excluded. Remaining volume is sufficient. |
| **Variance / separability** | Normal delay centres at 1.89 days (CV 0.92, i.e. natural variation); labelled anomalies average 16.85 days. Separation ratio ≈ 8.6 — clearly distinguishable. |
| **Labelled anomaly rate** | 34/426 = 7.98%, within 5–10%. Severity 7 HIGH / 17 MEDIUM / 10 LOW; magnitude 17 strong / 17 subtle. |

**Verdict: `PROCEED`.** Best data completeness of the three use cases, adequate
volume per category, and clear separation. Thin suppliers fall back to their
category baseline; `SYN-SUP-05` is inactive in the final period and exercises
recent-history behaviour.

---

## 3. Response-time deviation

Eligible record: quote linked to a requisition (requested date and quoted date).

| D-04 question | Answer |
|---|---|
| **Data points** | 582 eligible of 582 candidate quotes (100%). Per category: COMPONENTS 308 (204 in last 12 months), LOGISTICS 144 (96), SERVICES 130 (88). 11 of 12 suppliers contribute; `SYN-SUP-08` has none. |
| **Missing data** | 0% — every quote has both dates. |
| **Variance / separability** | Normal response centres at 4.17 days (CV 0.55); labelled anomalies average 16.87 days. Separation ratio ≈ 5.6 — the weakest of the three, but still clearly separable. |
| **Labelled anomaly rate** | 47/582 = 8.08%, within 5–10%. Severity 9 HIGH / 24 MEDIUM / 14 LOW; magnitude 24 strong / 23 subtle. |

**Verdict: `PROCEED`.** Largest and most complete use case. The lower separation
ratio reflects genuine day-to-day variation in response times and is the most
realistic of the three signals; it is the best candidate to show measurable
improvement over a deterministic baseline. `SYN-SUP-08` yields
`INSUFFICIENT_DATA` by design.

---

## Synthesis and D-04 status

All three use cases meet the D-04 input expectations on this dataset: at least
12 months of history, 5–10% labelled anomalies, adequate volume per category,
and normal/anomalous populations that are distinguishable in business terms.
`price_deviation` and `lead_time` have the cleanest separation; `response_time`
has the most complete data and the most realistic variability.

**Candidate use cases for the D-04 gate:** price deviation, lead-time deviation,
response time.

This assessment is an input only. It does not authorize ML work, and the
deterministic baseline required before ML (SDD `002-deterministic-baselines`) is
still to be established. The D-04 human decision remains open and must weigh the
synthetic-limitation caveats above.
