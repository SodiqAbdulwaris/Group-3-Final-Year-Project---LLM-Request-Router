# D-003: Hard rules before prompt-aware prediction

## Status
Accepted

## Date
2026-12-16

## Decision
Every request first passes hard filters: capability, context, privacy, health and affordability. Only then do we classify the prompt, retrieve similar past requests and estimate quality. The classifier may add requirements; it may never weaken a client restriction.

## Why
This makes the system safe and easy to explain. A smart predictor must never be able to talk the router into sending sensitive data abroad or calling a model that cannot handle the request.

## What we rejected
- **Predict first, filter later:** wastes work and risks leaking data into estimates.
- **One blended score for everything:** hard rules would become negotiable.
- **Classifier chooses the model:** mixes two jobs and makes failures hard to debug.

## What this affects
- `plan/work-units/phase-1.md`
- `plan/work-units/phase-3.md`
- `docs/architecture/overview.md`

## Revisit if
The proposal changes to allow soft policies that may be traded off. Even then, keep capability, privacy and budget as hard rules.
