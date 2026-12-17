# Build plan index

This folder answers **what do we do next?**. The `docs/` folder answers **why did we decide that?**.

- Decisions: `docs/decisions/`
- Assumptions: `docs/assumptions/`
- Architecture: `docs/architecture/`
- Evaluation plan: `docs/evaluation/`
- Design source: `docs/System Walkthrough - How the Router Works.md`

## Method

We use an evidence-gated method: phases contain work units; each work unit is reviewed; each phase closes with a gate. See `process/evidence-gated-scrum.md` and D-001.

## Phase map

| Phase | Outcome | Work units | Gate |
|---|---|---|---|
| 0 | Decisions and contracts are frozen | `work-units/phase-0.md` | `phases/phase-0.md` |
| 1 | One local model works end to end | `work-units/phase-1.md` | `phases/phase-1.md` |
| 2 | Money and reliability work | `work-units/phase-2.md` | `phases/phase-2.md` |
| 3 | Prompt-aware routing works on validation data | `work-units/phase-3.md` | `phases/phase-3.md` |
| 4 | Evidence is measured and reported | `work-units/phase-4.md` | `phases/phase-4.md` |
| 5 | Operations, docs and defence are ready | `work-units/phase-5.md` | `phases/phase-5.md` |

## Capacity rule

Phases are elastic, not calendar promises. During exams we take small work units; during holidays/free periods we take larger ones. See `process/capacity-and-adjustment.md`.

## Rules

1. Do not start a phase before its previous gate passes.
2. Do not mark a work unit done without a test, demo or decision note.
3. Do not change a frozen contract without a new decision note.
4. Do not compress a phase gate. Compress the phase's scope instead.
5. Every owner has a backup from Phase 0.
6. Decide only what blocks the current phase. The remaining `[Open decision]` items keep their scheduled phase; see `docs/decisions/phase-0-proposals.md`.

## Risks

See `risks.md` and `docs/assumptions/`.
