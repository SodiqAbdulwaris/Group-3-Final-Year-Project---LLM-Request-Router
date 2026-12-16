# D-006: Build method sign-off rule

## Status
Accepted

## Date
2026-12-16

## Decision
A work unit is accepted by the team lead and team consensus. A phase gate is accepted the same way. The supervisor is consulted or informed at phase gates and for the named sign-off items, not at every unit review. If consensus is not reached within one working day, the team lead decides and records the reason.

## Why
Routine reviews must stay quick, but the supervisor still needs visibility at the points that affect the defence. The one-day rule stops “let's discuss it again” from blocking the build.

## What we rejected
- **Supervisor approving every unit:** too slow.
- **Team lead only:** faster, but weak shared ownership.
- **Full consensus with no tie-break:** can stall indefinitely.

## What this affects
- `plan/process/evidence-gated-scrum.md`
- `plan/phases/`

## Revisit if
The supervisor asks to approve a specific work unit. Add that to the phase note rather than changing the whole method.
