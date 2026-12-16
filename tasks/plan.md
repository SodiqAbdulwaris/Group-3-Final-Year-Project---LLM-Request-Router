# Implementation Plan: Group 3 LLM Request Router

## Overview

We are building the system described in `docs/System Walkthrough - How the Router Works.md`: one OpenAI-compatible gateway that checks the caller, removes models that cannot serve the request, estimates how suitable the remaining models are, chooses the cheapest feasible one, and handles failures safely.

This plan is the build order. It is still **planning only**: no implementation starts until Phase 0 is approved by the team lead and supervisor where needed. The walkthrough remains the design source of truth; this file only slices it into work.

## Working assumptions

These come from the walkthrough. Confirm them in T0.1 before code starts.

- Backend language: Python, with a small FastAPI-style HTTP service.
- Data store: PostgreSQL for registry, request records, reservations and evidence metadata.
- Machine learning: scikit-learn plus sentence-transformers; exact k-NN first.
- Model backends: one hosted OpenAI-compatible provider and at least one local Ollama deployment.
- Hardware: two RTX 4070 laptops with 8 GB GPU memory for local models.
- Evaluation: fixed train/validation/test split; test partition stays untouched until the analysis plan is frozen.
- FR-17 monitoring is a “Should”. Wizard, scheduled active probes, new-model onboarding, quality cascade and full dashboard are extensions, not version-one Must items.

If any assumption is wrong, change this file before T0.1 closes. Do not silently work around it.

## Architecture decisions

1. **One modular application, not separate services.** Filter, predictor, selector, executor, accountant and health tracker are modules in one app.
2. **Hard rules come before intelligence.** Capability, context, privacy, health and budget filters run before classification and prediction.
3. **The classifier is not the router.** It produces task, difficulty and capability needs. The selector makes the choice.
4. **Request vectors and model outcomes are separate.** The index holds prompt vectors; the outcome table holds model scores on those prompts.
5. **Selection is cheapest-feasible.** Among models that pass the quality floor, cost cap and deadline, choose the cheapest; tie-break by lower latency then stable deployment ID.
6. **A retry is a new constrained attempt.** Re-run filters with the remaining budget and deadline. Never splice streams and never auto-retry unsafe calls.
7. **Facts are versioned.** Model revisions, prices and policies are immutable versions; secrets live outside the database.
8. **Start simple on retrieval.** Exact k-NN first. Add HNSW only if measured p95 overhead demands it.
9. **No online learning in version one.** Live decisions are logged; calibration is an offline, reviewed step.
10. **Borrow from Tokedex selectively.** Keep capability fidelity, health/cooldown ideas, bounded fallback and redacted decision logs. Skip its catalogue generator, teams/SSO, all dialects and replicated health state.

## Task list

### Phase 0 — Decision freeze (no code)

- [ ] **T0.1** Freeze scope, stack and open decisions ( Solomon + Waris)
- [ ] **T0.2** Freeze API and error contract (Waris + Maryam)
- [ ] **T0.3** Freeze evaluation protocol before looking at test outcomes (Wahida + Solomon)

**Checkpoint P0:** every `[Open decision]` that affects version one has a dated decision note; the team lead has approved the plan; supervisor sign-off items are recorded.

### Phase 1 — Walking skeleton (one local model, no ML)

- [ ] **T1.1** Create repo skeleton, config and test runner (Waris)
- [ ] **T1.2** Registry schema and seed one authorised local deployment (Waris + Maryam)
- [ ] **T1.3** API endpoint with auth, validation and correlation ID (Maryam + Waris)
- [ ] **T1.4** Hard filter and explicit infeasible result (Solomon + Waris)
- [ ] **T1.5** Static cheapest-feasible selection and one real Ollama call (Solomon + Waris)

**Checkpoint P1:** a client can send one request, get a response from a local model or a clear infeasible error, and no raw prompt is logged.

### Phase 2 — Money, hosted model and reliability

- [ ] **T2.1** Add one hosted OpenAI-compatible adapter with protected secret reference (Waris)
- [ ] **T2.2** Budget reservation, reconciliation and held uncertain spend (Maryam)
- [ ] **T2.3** Health tracking and closed/open/half-open breaker (Solomon + Maryam)
- [ ] **T2.4** Bounded fallback with rechecks, no unsafe retry and no stream splicing (Solomon + Waris)

**Checkpoint P2:** a timeout on one deployment falls back to another within the attempt limit; the breaker opens; uncertain spend stays reserved.

### Phase 3 — Prompt-aware evidence

- [ ] **T3.1** Inspect dataset, check licence/coverage and create grouped split (Wahida + Solomon)
- [ ] **T3.2** Embed permitted requests and build exact k-NN index (Solomon)
- [ ] **T3.3** Task classifier, capability needs and difficulty feature (Solomon)
- [ ] **T3.4** Quality estimator with insufficient-evidence flag (Solomon + Wahida)
- [ ] **T3.5** Selector uses predicted quality, cost and latency (Solomon + Maryam)

**Checkpoint P3:** the hybrid route runs on validation data; each signal can be switched off for an ablation.

### Phase 4 — Evaluation

- [ ] **T4.1** Replay harness and all baseline arms (Maryam + Wahida)
- [ ] **T4.2** Capped live pilot and p95 gateway overhead measurement (Maryam)
- [ ] **T4.3** Local failure-injection suite and completion-rate report (Wahida + Maryam)
- [ ] **T4.4** Statistics and report against the NFR targets (Wahida)
- [ ] **T4.5** New-model onboarding script — extension, only if Must items are green (Solomon)

**Checkpoint P4:** every arm is scored on the same requests; results are reported with intervals and sample counts; no target is changed after seeing test outcomes.

### Phase 5 — Operations and defence

- [ ] **T5.1** Monitoring view or read-only export, no raw prompts (Kabiru)
- [ ] **T5.2** Security checks: SSRF, secret handling and log redaction (Waris + Maryam)
- [ ] **T5.3** Deployment and API documentation (Kabiru + Wahida)
- [ ] **T5.4** Decision log and defence questions (Wahida + Solomon)

**Checkpoint P5:** all Must requirements are green; extensions are labelled as such; the project is ready for review.

## Parallel workstreams

Safe to run at the same time **after P0**:

- **Workstream A — API and registry:** T1.1 to T1.3, then T1.4/T1.5.
- **Workstream B — data and ML:** T3.1 and T3.2 can start while A builds the skeleton, because they only need the data contract.
- **Workstream C — evaluation harness:** T4.1 can be scaffolded once the API contract is frozen.
- **Workstream D — frontend:** T5.1 can begin after T0.2 defines the response and error shapes.

Must be sequential: database migrations, selector changes shared with the executor, and anything that changes the API contract.

## Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Scope creep into dashboard, wizard or onboarding | High | Mark as extension; do not build until Must items are green |
| Local cost basis chosen too low, so local models always win | High | Use explicit basis plus half/normal/double sensitivity check (A2) |
| Embedding or k-NN breaks the 100 ms overhead target | High | Measure embedding early; exact k-NN first; HNSW only if needed |
| Data leakage makes results look better than reality | High | Grouped split; fit only on train/validation; test outcomes stay out of retrieval |
| No aligned scored outputs for chosen models | High | Freeze 3–4 model pool early; never fill gaps with unrelated averages |
| Uncertain spend is released too early | Medium | Keep reservation held until usage is known or conservatively charged |
| Secrets or raw prompts appear in logs | High | Secret store by reference; redacted decision records; log test in T5.2 |
| Open decisions drift during build | Medium | Dated decision notes; `[Open decision]` until recorded |
| Adriel has no assigned role in `docs/tasks.md` | Medium | Assign in T0.1 before work is distributed |

## Open questions to settle in T0.1

- Is the assumed Python/FastAPI/PostgreSQL stack confirmed?
- Is the 3–4 model evaluated pool confirmed, and which models?
- What is the local cost basis method (A2)?
- How is data location stored and who may loosen a policy (S3)?
- Which failures are retryable, attempt allowance and breaker thresholds (R1)?
- What triggers “insufficient evidence” (P7)?
- How does a client ask the router to choose and name a policy (A4)?
- Is FR-17 monitoring a Must or still a Should?
- What will Adriel own?

## Immediate next steps (this week)

1. Hold a 60-minute decision meeting for the open questions above.
2. Write short dated notes under `docs/decisions/` for each decision.
3. Approve or edit this plan with the team lead.
4. Create the task tracker from `tasks/todo.md`.
5. Start Workstream A and Workstream B in parallel after P0 is signed off.

Skipped for now: no implementation, no technology benchmark, and no re-read of the DOCX proposal or slides. Risk: the sprint window in the walkthrough began in November 2026, so the decision-freeze phase is already late and should be compressed into this week.
