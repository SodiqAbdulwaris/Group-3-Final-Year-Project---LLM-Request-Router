# Assumptions

This folder holds things we **believe to be true but have not proved yet**. An assumption is not a decision. It must have a check that turns it into a fact or forces us to change the plan.

Use one file per assumption:

```text
A-001-short-title.md
A-002-short-title.md
...
```

Each note should have:

```markdown
# A-XXX: Short title

## Status
Open | Validated | Invalidated

## Date
YYYY-MM-DD

## Assumption
One plain sentence.

## Why we believe it
The evidence we have right now.

## How to validate
The smallest check that would prove or disprove it.

## If it is wrong
What we change in the plan.
```

Rules:

- Never write an assumption as a fact in a phase or work-unit note.
- Link decisions to assumptions when a decision depends on one.
- When validated, update the status but keep the note. History is useful.

## Index

| ID | Assumption | Status |
|---|---|---|
| A-001 | Six members can be split into six tracks, with backups for inactive members | Open |
| A-002 | Two RTX 4070 laptops and a small hosted budget are enough | Open |
| A-003 | Scored benchmark data with aligned outcomes is available and licensed | Open |
| A-004 | Embedding plus k-NN can stay within the 100 ms overhead target | Open |
| A-005 | Supervisor is available at phase gates for sign-off items | Open |
