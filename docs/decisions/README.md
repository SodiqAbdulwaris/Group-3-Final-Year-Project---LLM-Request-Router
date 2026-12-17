# Decisions

This folder holds decisions we have made and want to remember. It is not a task list. A decision note explains **why** we chose something, what we rejected, and what the choice affects.

Use one file per decision:

```text
D-001-short-title.md
D-002-short-title.md
...
```

Each note should have:

```markdown
# D-XXX: Short title

## Status
Accepted | Proposed | Open | Superseded by D-XXX

## Date
YYYY-MM-DD

## Decision
One or two plain sentences.

## Why
The reason, in words a non-technical teammate can follow.

## What we rejected
The other options and why we did not take them.

## What this affects
Which files, tasks or tests this decision changes.

## Revisit if
The condition that would make us change this decision.
```

Rules:

- Do not delete an old decision. Write a new one that says it supersedes the old one.
- Do not write “the system does” for something that is still `Proposed` or `Open`.
- Link a work unit to a decision ID when the work unit depends on it.
- Supervisor sign-off items are marked in the note, not assumed approved.

## Index

| ID | Decision | Status | Affects |
|---|---|---|---|
| D-001 | Evidence-gated build method | Accepted | plan/process |
| D-002 | Python backend, React monitoring frontend | Accepted with scope limit | codebase, frontend |
| D-003 | Hard rules before prompt-aware prediction | Accepted | routing |
| D-004 | Versioned data and secrets outside the database | Accepted | database, security |
| D-005 | Evaluation evidence is a phase gate | Accepted | evaluation, defence |
| D-006 | Build method sign-off rule | Accepted | reviews |

### Not yet decisions

| File | Status | What it is |
|---|---|---|
| `phase-0-proposals.md` | Proposed | One-page meeting pack for the walkthrough's open decisions. Tick an item, then write its `D-XXX` note. |
| `../evaluation/analysis-plan.md` | Proposed — freeze at T0.3 | Committed targets, arms and definitions. Sample sizes stay blank until the power check. |

Only the decisions that block a phase need to be made at that phase. The rest keep their `[Open decision]` tag and a scheduled phase; see the bottom of `phase-0-proposals.md`.
