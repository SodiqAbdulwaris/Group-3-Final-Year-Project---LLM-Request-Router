# D-005: Evaluation evidence is a phase gate

## Status
Accepted

## Date
2026-12-16

## Decision
Phase 4 cannot close until every evaluation arm has been run on the same requests and reported with intervals, sample counts and the fixed NFR targets. A simpler arm matching the hybrid is a valid result.

## Why
The project claim is not “we built a router”. It is “we built a router that is nearly as good, cheaper, under the overhead limit and safe under failures”. Those claims need evidence before the defence.

## What we rejected
- **A demo-only finish:** weak defence evidence.
- **Changing targets after seeing results:** makes the result untrustworthy and hard to defend.
- **Reporting only the hybrid arm:** hides whether the extra intelligence helped.

## What this affects
- `docs/evaluation/README.md`
- `plan/phases/phase-4.md`
- `plan/work-units/phase-4.md`

## Revisit if
The supervisor approves a different primary score or margin before the test partition is analysed. Record that as a new decision; do not edit this one retroactively.
