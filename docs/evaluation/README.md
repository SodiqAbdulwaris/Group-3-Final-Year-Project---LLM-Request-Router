# Evaluation

This folder will hold the fixed evaluation protocol and the results. Nothing here is a result yet.

The source of truth for the targets is `docs/System Walkthrough - How the Router Works.md`, sections 11 and 13.

## Targets to copy into the analysis plan

| ID | Target |
|---|---|
| NFR-01 | Quality within 2 percentage points of the best single model |
| NFR-02 | Cost per completed request at least 20% lower |
| NFR-03 | p95 gateway overhead at most 100 ms |
| NFR-04 | At least 95% completion under each injected failure type |
| NFR-05 | Zero unreported hard-constraint violations |
| NFR-06 | Brier score below a constant-probability predictor |
| NFR-09 | Independent rerun reproduces quality within 1 point and cost within 5% |

## Files expected here

```text
analysis-plan.md     # frozen before test outcomes are read
replay.md            # quality and cost from stored outcomes
pilot.md             # latency and gateway overhead
failures.md          # injected fault completion rates
report.md            # final answer against the NFR targets
```

## Rule

Do not write a number in these files unless it came from a recordable run. Invented walkthrough numbers stay in the walkthrough.
