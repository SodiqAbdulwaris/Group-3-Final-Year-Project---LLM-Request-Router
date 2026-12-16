# A-004: Prompt-aware work fits the 100 ms target

## Status
Open

## Date
2026-12-16

## Assumption
Embedding, exact k-NN lookup, classification and prediction can run within the p95 100 ms gateway overhead target on the team's hardware.

## Why we believe it
The walkthrough expects a small embedding model and exact k-NN first. These are cheap at small index sizes, but this has not been measured.

## How to validate
Measure each component separately in Phase 3, then measure the full gateway path against paired direct calls in T4.2.

## If it is wrong
Use a smaller embedding model, reduce k, precompute more offline, or keep the prompt-aware path as an ablation and ship the rule-based router. Do not delete the overhead target.
