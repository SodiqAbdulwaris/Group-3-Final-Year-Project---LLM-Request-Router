# Analysis plan

Status: **Proposed — must be frozen at T0.3 before the test partition is read.** Source: walkthrough sections 11.2, 11.3 and 13.

## Committed targets (copy unchanged)

| ID | Target |
|---|---|
| NFR-01 | Quality within 2 percentage points of the best single model; lower limit of a one-sided 95% interval above −2 points |
| NFR-02 | Cost per completed request at least 20% lower than the best-single-model reference |
| NFR-03 | p95 gateway overhead at most 100 ms, excluding generation, on paired direct and gateway calls |
| NFR-04 | At least 95% of eligible requests completed under each injected failure type |
| NFR-05 | Zero unreported hard-constraint violations; concurrency and reservation assertions pass |
| NFR-06 | Brier score below a constant-probability predictor on held-out requests |
| NFR-09 | Independent rerun reproduces quality within 1 point and cost within 5% |

No target changes after test outcomes are seen. A change needs a dated decision note and supervisor approval.

## Arms (same requests, same eligible candidates and caps)

- Fixed model (best on validation is the reference)
- Cheapest eligible
- Rule-based task routing
- Lightweight learned predictor
- Hybrid
- Component ablations: no embeddings; no task/difficulty features; optional retrieval-only
- Utility variant
- Optional cascade — extension, not a v1 Must item

Ablations change only the named component. Replay and live results are reported separately; replay does not claim to measure live latency.

## Definitions to freeze before any run

- **Quality score (S1):** macro-average of each dataset's native score over task families. Run the bootstrap power check first; if the interval half-width is already near 2 points, get more data or widen the margin with a recorded reason.
- **Interrupted streams (R4):** before-first-byte is recoverable and counted toward NFR-04; after-first-byte is reported separately and is not counted as a failure to complete, because splicing is forbidden.
- **Primary latency measure (NFR-03):** p95 gateway overhead, excluding generation, from paired direct and gateway calls.
- **Success event (P6):** binary, score at or above the dataset's pass mark.
- **Split:** group related prompts and duplicates; fit only on train/validation; test partition stays unread until this plan is frozen.

## Still to fill before T0.3 closes

- [ ] Sample sizes and stopping rule (from the pilot and power check)
- [ ] Interval method and confidence level (one-sided 95% for NFR-01)
- [ ] Task-family weights for the macro-average
- [ ] Exact dataset revision, licence and model-overlap record
- [ ] Names and pinned versions of the evaluated pool (P8)
- [ ] Insufficient-evidence thresholds (P7) — may stay open until Phase 3

These are deliberately blank. Do not fill them with invented numbers.
