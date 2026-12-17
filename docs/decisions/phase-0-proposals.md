# Phase 0 decision proposals

Status: **Proposed**. Nothing here is accepted until the team lead and team agree, and the items marked *supervisor* are recorded in writing. Source: `docs/System Walkthrough - How the Router Works.md`, section 13.

## How to use this at the meeting

For each row, agree or change the recommended choice. Tick **Accept?** and the owner writes a short `D-XXX` note using the template in `README.md`. Anything left unticked stays `[Open decision]` and keeps its scheduled phase — do not guess it just to clear the list.

## Decisions blocking Phase 0 or Phase 1

| ID | Recommended choice (plain language) | Why | Blocks | Sign-off | Accept? |
|---|---|---|---|---|---|
| **P8** | One small local Ollama model, one cheap/mid hosted model, one frontier hosted model. Add a fourth only if time and budget allow. Freeze exact IDs and versions after the licence and outcome-overlap check. | Gives a real local deployment for failure injection and a small/mid/frontier spread, while keeping hosted spend inside the cap. | Dataset work, T1.2 | Supervisor | ☐ |
| **S1** | Primary score = macro-average of each dataset's native score across task families. Keep the 2-point margin, but run the bootstrap power check before the test set is analysed. | Stops one large dataset dominating, and avoids a judge model adding its own noise. | `analysis-plan.md` | Supervisor | ☐ |
| **R4** | Split interrupted streams into *before first byte* (recoverable, 95% target applies) and *after first byte* (cannot complete by design, reported separately). Write this into the analysis plan before any run. | Matches the no-splicing rule and keeps the denominator honest. | `analysis-plan.md`, T4.3 | Supervisor | ☐ |
| **A1** | Provider keys supplied by deployment configuration (environment variables or compose secrets), referenced by name. No key-entry screen in version one. | Simplest, nothing sensitive in the database or logs, enough for a capped pilot. | T2.1 | Team | ☐ |
| **A4** | Reserved model name (for example `router-auto`) plus an optional policy reference, with a default policy per client key. | Existing OpenAI-style clients keep working; administrators control the default. | T0.2 API contract | Team | ☐ |
| **R3** | Seven error types: validation, authentication, infeasible, budget, execution, exhausted, cancelled. Standard HTTP status each, correlation ID always, coarse reasons to the client, full exclusion detail in the admin log. "No healthy deployment" is infeasible with a health reason. | Avoids leaking the model pool, stays easy to document and test. | T0.2, T1.3 | Team | ☐ |
| **S3** | Enumerated deployment location (on premises / in-country / abroad) plus an allowed-locations list in the policy. A client policy may only **tighten** the administrator's list. Five scenario tests, including "client allows abroad but admin forbids it". | Simple and testable; maps the cross-border concern without claiming legal compliance. | T1.4 filter | Team + supervisor view | ☐ |
| **S4** | Nested caps in one transaction: global hard cap checked first, then the policy's per-request cap. | The global cap protects real money; the per-request cap stops one runaway request. | T2.2 | Team + budget | ☐ |
| **A2** | Local cost basis = electricity plus simple hardware depreciation per million tokens, from measured tokens/second and power draw, stored with its parameters. Re-run the key comparisons at half, normal, double and zero basis. | Explicit and defensible; the sensitivity check answers "you picked the basis so local always wins". | T1.5, cost model | Team | ☐ |
| **R2** | Default safe to retry for plain text with no tools; default unsafe whenever tools or function calls are present. An explicit client flag can opt in. | Conservative by default, but clients that know better can opt in. | T0.2, T2.4 | Team | ☐ |
| **Adriel's track** | Adriel owns **registry and data**: versioned model/price/policy tables, config and seed scripts. Waris is backup. Recorded in `docs/tasks.md` after agreement. | Fills the one unassigned role and takes the data slice off the architecture track. | Task assignment, T1.2 | Team | ☐ |

## Decisions blocking Phase 2 (starting values, tune in Phase 4)

| ID | Recommended choice (plain language) | Why | Accept? |
|---|---|---|---|
| **R1** | Retry connection errors, timeouts, 429 and 5xx; never 4xx client errors. Allow a malformed response one retry on a different deployment. Three attempts total (original + two fallbacks). Breaker opens after three consecutive failures. Cooldown starts at ~30 s and doubles to a cap. One synthetic probe in half-open. Attempt timeout = smaller of a per-deployment p99-based value and remaining deadline minus a safety margin. | Simplest to test; a synthetic probe does not risk a client request. These are starting points, not findings — tune with failure injection before the test run. | ☐ |
| **R5** | Use the provider's usage record where one exists; otherwise conservatively charge after a fixed waiting time; allow an administrator override. | Never frees money early, but cannot lock the budget forever. | ☐ |

## Scope decisions (settle now, build later)

| ID | Recommended choice | Why | Sign-off | Accept? |
|---|---|---|---|---|
| **N1** | Document onboarding as a designed extension. Ship a script that wraps the evaluation harness only if all Must items are green. | Almost no extra build, demonstrates the design generalises. | Supervisor | ☐ |
| **N3** | Hosted-model onboarding is outside the version-one pilot cap. Local models cost time, not dollars. | Keeps the capped pilot clean. | Supervisor | ☐ |

## Scheduled later — leave open until the named phase

| IDs | Decide in |
|---|---|
| P2 (task labels), P3 (difficulty), P4 (embedding, k, weighting) | Phase 3, after data inspection |
| P1 (estimator form), P6 (calibration), P7 (insufficient evidence), P9 (output length/latency), S2 (utility weights) | Phase 3, on validation data |
| P5 (index type, vector storage), P10 (live outcomes in index) | Phase 3 / future work |
| A3 (wizard, active probes, retire semantics) | Phase 5, only if Must items are green |
| N2 (subset size, judge-needed tasks), N4 (evidence thresholds) | Phase 4, only if onboarding is funded |

## Supervisor sign-off list to send in writing

P8 (pool), S1 (score and margin), R4 (interrupted-stream counting), N1 (onboarding scope), N3 (onboarding budget), plus dataset licences and the hybrid direction itself. Record each answer as a decision note; do not assume approval from silence.
