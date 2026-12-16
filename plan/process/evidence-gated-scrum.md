# Evidence-gated build method

This is our version of Scrum. It keeps the useful part — small reviewed units — but does not force a fixed date to decide whether a research system is ready.

See D-001 and D-006.

## Definitions

| Word | Meaning |
|---|---|
| Phase | A outcome we must prove before moving on |
| Work unit | One checklist item from `plan/work-units/` |
| Unit review | Quick check that one work unit is done |
| Phase gate | Full review and test of everything in the phase |

## The loop

```text
Phase opens
  Work unit -> review -> work unit -> review -> ...
  Phase review + integration test
  Gate decision
  Next phase planning starts
```

## Unit review checklist

The owner shows:

- [ ] What changed.
- [ ] The test or demo that proves it works.
- [ ] The decision note, evidence or log produced.
- [ ] What was deliberately not done.
- [ ] Which assumption, if any, this validated.

Sign-off: team lead + team consensus. If consensus is not reached within one working day, the team lead decides and records why (D-006).

## Phase gate checklist

- [ ] All work units in the phase accepted.
- [ ] One integration run across the phase.
- [ ] Security/privacy check: no raw prompts, no secrets in logs.
- [ ] Decisions and assumptions updated.
- [ ] Supervisor consulted or informed where needed.
- [ ] Team lead records gate result.

## Overlap rule

Allowed before a gate passes:

- planning the next phase;
- writing decision or assumption notes;
- inspecting data;
- scaffolding tests;
- preparing diagrams or report sections.

Not allowed before a gate passes:

- merging core code for the next phase;
- changing a frozen API or evaluation protocol quietly;
- calling a phase done because time ran out.

## Why this fits a final-year project

The supervisor needs evidence, not just a demo. This method produces evidence at every level: a test for a unit, a decision note for a choice, a gate record for a phase, and a final report from Phase 4.
