# D-001: Evidence-gated build method

## Status
Accepted

## Date
2026-12-16

## Decision
We will run the build in **phases**. Each phase contains **work units**. Every work unit is reviewed when it is done. A phase only closes after all its work units pass and a phase review is held.

## Why
The project is a final-year system, so the evidence matters as much as the code. A phase gate forces us to keep decision notes, tests and results before we move on. It also lets us adjust workload during exam periods without pretending a fixed sprint deadline was met.

## What we rejected
- **Pure calendar sprints:** they push us to call something “done” because the week ended.
- **One big build at the end:** too risky; problems would be found too late.
- **Rolling reviews with no phase gate:** easy to drift into unfinished modules.

## What this affects
- `plan/process/evidence-gated-scrum.md`
- `plan/phases/`
- All work units in `plan/work-units/`

## Revisit if
The team finds the review load is stopping real progress. In that case, shorten the review checklist, not the evidence requirement.
