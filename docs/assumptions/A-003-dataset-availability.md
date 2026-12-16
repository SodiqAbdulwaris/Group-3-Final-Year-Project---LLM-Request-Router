# A-003: Aligned scored data is available

## Status
Open

## Date
2026-12-16

## Assumption
We can find licensed benchmark data where the same prompts were scored by the models in our evaluated pool.

## Why we believe it
The walkthrough names RouterBench and LLMRouterBench as starting points and makes licence/coverage checks a Phase 3 task.

## How to validate
In T3.1, record dataset revision, licence, model overlap and aligned task keys. Freeze the 3–4 model pool only after this check.

## If it is wrong
Reduce the pool to models with aligned outcomes, or score a small local set ourselves. Never fill missing outcomes with unrelated benchmark averages.
