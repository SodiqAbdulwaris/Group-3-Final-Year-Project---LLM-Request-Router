# 5. Check against the Group 3 walkthrough

Purpose: compare our Tokedex study with `docs/System Walkthrough - How the Router Works.md`, which is the team's own plain-language design guide. This file keeps the parts that change or confirm our earlier notes.

Source checked: `[Group 3 walkthrough]` (all sections, 1 to 14). Earlier notes were a first pass; this file is the check against the full walkthrough.

## Short version for teammates

The walkthrough already contains most of the software requirements we need. Tokedex is useful as a mature example of a gateway: it checks access, filters models, handles failures, and explains decisions. Our project keeps those ideas, but its main difference is the **prompt-aware part**: we classify the task, look up similar past scored prompts, estimate quality, then choose the cheapest model that passes all hard rules.

The walkthrough is a **design**, not a result. It says clearly that all example names, prices and latencies are invented, and that no benchmark or measurement exists yet. `[Walkthrough, opening note and end note]`

## How to read the walkthrough

It tags every statement so nobody mistakes a suggestion for a committed requirement. `[Walkthrough, “How to read the tags”]`

| Tag | Plain meaning | What we should do |
|---|---|---|
| **[Draft x.y]** / **[Draft FR-…]** | The team's written plan | Safe to call a requirement |
| **[Extension]** | A reasonable idea, not yet committed | Say “we could” or “one option is” |
| **[Open decision]** | Still to be decided or tested | Do not pretend it is settled |

This matters for our study: Tokedex docs often describe what the shipped system does. Our walkthrough describes what we plan to build. We must not mix the two.

## Software requirements confirmed by the walkthrough, in plain words

The walkthrough's full requirement map is in section 14. Grouped for quick reading, the app must:

| Area | Plain requirement | Walkthrough tag |
|---|---|---|
| Client interface | Offer one OpenAI-compatible endpoint and clear error outcomes | FR-01, FR-02 |
| Administrator setup | Register models, capabilities, context windows and authorised deployments | FR-03 |
| Hard rules | Remove models that cannot serve the request: capability, context, privacy, health or affordability | FR-04 |
| Prompt analysis | Label the task and required capabilities, but never weaken a client restriction | FR-05 |
| Past evidence | Retrieve only permitted similar past requests; support an embeddings-off comparison | FR-06 |
| Quality estimate | Estimate quality per model and expose “insufficient evidence” | FR-07 |
| Selection | Apply quality floor, cost cap and deadline, then choose the cheapest feasible model | FR-08, section 9 |
| Refusal | Return an explicit infeasible result when no model fits; call nothing and spend nothing | FR-09 |
| Money | Reserve budget before dispatch, reconcile after, and keep uncertain spend reserved | FR-10 |
| Model access | Support at least one hosted API and one local engine | FR-11 |
| Reliability | Track health with closed/open/half-open states | FR-12 |
| Fallback | Retry only when allowed, recheck every rule, and keep attempts finite | FR-13 |
| Safety | Never splice a failed stream into another model's output; never auto-retry unsafe calls | FR-14 |
| Monitoring | Record redacted decisions, no raw prompts or credentials by default | FR-15 |
| Evaluation | Run baselines, ablations, calibration and injected failures | FR-16 |
| Operations | Provide a monitoring view or export | FR-17 |
| Scope | No reinforcement learning and no response fusion | FR-20 |

## The route path, confirmed

The walkthrough gives 17 ordered steps. `[Walkthrough section 5.1]` In plain words:

```text
check caller -> validate -> set attempts/deadline -> hard filter
-> classify task -> re-filter -> retrieve similar past requests
-> estimate quality/cost/latency -> keep feasible models
-> refuse if none -> choose cheapest -> reserve money -> call model
-> settle cost -> log redacted decision -> return or recover
```

Two details are easy to miss:

1. **Hard rules come before intelligence.** A clever classifier can add a restriction, but it cannot relax one. `[Walkthrough FR-05, 3.6.5]`
2. **A retry is a new constrained attempt.** It runs the filters again with the remaining budget and deadline; it is not a continuation of the first try. `[Walkthrough section 6]`

## What matches Tokedex

| Tokedex idea | In our walkthrough? | Decision |
|---|---|---|
| One entry point for clients | Yes | Keep |
| Check the caller before routing | Yes | Keep |
| Remove models that cannot serve the request | Yes | Keep |
| Capability fidelity: refuse instead of silently downgrading | Yes, strongly | Keep |
| Health and cooldown/circuit breaker | Yes | Adapt: simpler single-process version |
| Bounded fallback with failure classes | Yes | Adapt: our own finite allowance |
| Explainable, redacted decision record | Yes | Keep |
| Local hosted-compatible endpoints | Yes | Keep |
| Cost/budget tracking | Yes, with reservation and reconciliation | Adapt for FYP scale |
| Ranking from compiled benchmark facts | Partly; we have our own estimates | Adapt, do not copy |
| Large catalogue generator, dashboards, teams, SSO, all dialects | No | Skip |

## What our project has that Tokedex does not

These are the real differences, not small variations:

- **Prompt-level signals.** Task type, difficulty and similar past prompts feed the quality estimate. `[Walkthrough sections 8.1 to 8.5]`
- **Insufficient evidence as a first-class result.** The system can say “I do not know” instead of inventing a score. `[Walkthrough FR-07, 8.7]`
- **Privacy/data location as a hard routing field.** `[Walkthrough FR-04, section 3.7]` Storage of the attribute is still an open decision. `[Walkthrough S3]`
- **Cheapest feasible after a quality floor.** Tokedex ranks by strategy facts; we choose cheapest among models predicted good enough. `[Walkthrough section 9]`
- **Explicit money reservation and reconciliation.** `[Walkthrough FR-10]`
- **No online learning in version one.** Logging feeds offline calibration only. `[Walkthrough 7.6, 8.3, P10]`

## Corrections to our earlier notes

Our first-pass notes are mostly consistent, but the walkthrough makes these points sharper:

1. **Privacy is not new to the requirements, only under-specified.** FR-04 already names privacy as a hard filter. The open decision is how to store the data-location attribute and who may relax a policy. `[Walkthrough S3]` Earlier notes said “add privacy”; read that as “make it first-class and testable”.
2. **The classifier is not a router.** It produces features and capability needs. The selector chooses the model. `[Walkthrough section 1, three responsibilities]`
3. **The index is over requests, not models.** Adding a new model adds a column to the outcome table; it does not rebuild the prompt index. `[Walkthrough 7.5.2]`
4. **A new model is not automatically a learned candidate.** Without quality evidence it is excluded or flagged, not quietly selected. `[Walkthrough 7.5.5]`
5. **Local cost is explicit, never silently zero.** `[Walkthrough 3.2, A2]` This is a fairness rule, not just an accounting detail.
6. **No live learning.** Live traffic is logged; it does not flow back into the index by itself. `[Walkthrough 8.3, 7.6]`
7. **Nice-to-have admin features are already separated.** Wizard, scheduled probes and full dashboard are extensions or lower-priority items. `[Walkthrough A3, FR-17]` Our “skip” labels are safe.

## Open decisions we must not quietly decide

The walkthrough lists many. The ones that most affect routing are:

- **S3**: how to store data-location rules and who may loosen them.
- **P1/P3/P4/P7**: estimator form, difficulty definition, embedding/k, and insufficient-evidence thresholds.
- **A2**: the local cost basis method.
- **R1/R2/R5**: retryable failures, safe-retry contract, and how uncertain spend is resolved.
- **R3**: error codes and how much reason detail the client sees.
- **P8/S1/R4/N1/N3**: items needing supervisor sign-off.

For notes and code, use `[Open decision]` until the team records a choice. Do not turn a recommendation from section 13 into a stated requirement.

## Useful evidence to borrow from Tokedex

Only borrow ideas that help us answer a walkthrough open decision:

- Tokedex's **capability-fidelity rule** is a good model for our FR-04 wording.
- Its **health/failure scope** ideas can inform R1 without copying the implementation.
- Its **bounded fallback** pattern can inform FR-13.
- Its **compiled catalogue** is a warning against hard-coding model facts in runtime code; our small registry/version tables serve the same purpose at FYP scale.

Do not borrow its built-in AA routers as our main selector. That would erase the prompt-aware difference.

## What to do next

1. Use the walkthrough's FR IDs in any new requirement note so teammates can find the source quickly.
2. Decide which section 13 recommendations become real decisions, especially S3, A2, R1 and P7.
3. Keep `docs/re/tokedex-routing-study/03-other-routing-information.md` as the argument for extra signals; the walkthrough confirms those signals are already part of the design.
4. When benchmarking, use the walkthrough's fixed targets: quality within 2 points, cost at least 20% lower, p95 overhead at most 100 ms, at least 95% completion under injected failures, and zero unreported hard-rule violations. These are targets, not results. `[Walkthrough NFR-01 to NFR-05]`

Skipped for now: I did not inspect the DOCX proposal or slides again, and I did not run any benchmark. Risk: some open decisions may already have been settled elsewhere in the team's `decisions/` notes, which are not in this docs folder yet.
