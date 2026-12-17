# Phase 0 work units

Accepted by team lead + team consensus (D-006). Verification commands may be updated in T0.1 if the stack changes.

## T0.1 — Freeze scope, stack and open decisions

- **Description:** Decide stack, evaluated pool, local cost basis, privacy attribute, retry rules, insufficient-evidence rule and Adriel's role. Record each as a dated note under `docs/decisions/`.
- **Acceptance:**
  - [ ] Blocking decisions from `docs/decisions/phase-0-proposals.md` agreed and written as `D-XXX` notes
  - [ ] Remaining `[Open decision]` items left open with a scheduled phase
  - [ ] Supervisor sign-off items (P8, S1, R4, N1, N3) requested in writing and recorded or escalated
  - [ ] `docs/assumptions/` corrected if needed
- **Verification:** team lead reviews decision notes and ticks the P0 gate
- **Dependencies:** none
- **Files:** `docs/decisions/*.md`, `docs/assumptions/*.md`
- **Owner:** Solomon + Waris · **Scope:** M

## T0.2 — Freeze API and error contract

- **Description:** Define the OpenAI-compatible request shape, how a client asks the router to choose, how policy is named, and error types with correlation IDs.
- **Acceptance:**
  - [ ] One example request and one example response/error written down
  - [ ] Errors include validation, authentication, infeasible, budget, execution, exhausted, cancelled
  - [ ] Frontend and backend owners confirm the shapes
- **Verification:** contract reviewed in T0.1 meeting; one sample request accepted by the agreed shape
- **Dependencies:** T0.1
- **Files:** `docs/architecture/api-contract.md`
- **Owner:** Waris + Maryam, Kabiru consulted · **Scope:** S

## T0.3 — Freeze evaluation protocol before test outcomes

- **Description:** Fix quality score, non-inferiority margin, primary latency measure, sample sizes, stopping rule and analysis methods before the held-out test set is touched.
- **Acceptance:**
  - [ ] NFR-01 to NFR-06 copied into the analysis plan unchanged
  - [ ] Baselines and ablations listed exactly as in walkthrough section 11.3
  - [ ] Split manifest with grouped duplicates recorded
- **Verification:** Wahida and Solomon sign `docs/evaluation/analysis-plan.md`; test partition remains unread
- **Dependencies:** T0.1
- **Files:** `docs/evaluation/analysis-plan.md`, `data/splits/`

The plan already contains the committed targets, arms and the S1/R4 definitions. Fill only the blank fields; do not invent sample sizes.
- **Owner:** Wahida + Solomon · **Scope:** M
