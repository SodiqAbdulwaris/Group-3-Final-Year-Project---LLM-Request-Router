# 2. Software requirements we may adapt from Tokedex

These are written in plain language. They are **observed Tokedex behaviors** plus suggestions for Group 3. They are not final requirements for our system yet. The full team walkthrough has now been checked in `05-walkthrough-check.md`; where this first-pass list and the walkthrough differ, use the walkthrough and its `[Draft]` / `[Extension]` tags.

Key words:

- **Keep** = useful and small enough for our project.
- **Adapt** = useful idea, but our version should be simpler or prompt-aware.
- **Skip** = too large, not needed for the proposal, or outside scope.

## A. Client and gateway requirements

### A1. Keep: one entry point

**Observed in Tokedex:** Clients can send OpenAI Chat Completions, OpenAI Responses, or Anthropic Messages requests to one gateway. `[Tokedex README]`

**Group 3 adaptation:** Keep one OpenAI-compatible entry point. Our proposal already uses an OpenAI-compatible interface. `[Group 3 walkthrough]`

### A2. Keep: check the caller before routing

**Observed in Tokedex:** The gateway owns authentication and authorization; routing does not begin from an unknown caller. `[Tokedex AGENTS.md]`, `[Group 3 walkthrough FR-02]`

**Plain requirement:** When a request arrives, the system shall check the client credential before choosing a model.

### A3. Adapt: operator-managed model list

**Observed in Tokedex:** Model/provider facts come from a compiled catalogue, not hand-written runtime tables. `[Tokedex AGENTS.md]`

**Group 3 adaptation:** Our project should store model, capability, deployment, price version, and policy version in a database, as our walkthrough already says. `[Group 3 walkthrough section 2]`

Do not copy Tokedex’s huge catalogue generator. A small admin screen or config file is enough for the project.

## B. Hard filter requirements

### B1. Keep: remove models that cannot serve the request

**Observed in Tokedex:** Before dispatch, the engine checks provider pin/order, caller authority, credentials, capabilities, and continuation state. `[Tokedex compiled-groups.ts]`

**Plain requirement:** When choosing candidates, the system shall remove any model that lacks a required capability or is not allowed for that caller.

### B2. Adapt: capability fidelity

**Observed in Tokedex:** The repository says requested capabilities must be preserved or the request must be refused; under `best_effort`, only approved approximations are allowed. `[Tokedex AGENTS.md capability fidelity]`

**Group 3 adaptation:** Keep this rule. It matches our hard filter: capability, context, privacy, health, and budget are hard rules. `[Group 3 walkthrough FR-04]`

**Plain requirement:** When a request cannot be served without dropping a required capability, the system shall refuse the request instead of silently downgrading it.

### B3. Adapt: local model support

**Observed in Tokedex:** `@tokedex/openai-compatible` connects to hosted or local Chat Completions endpoints; `@tokedex/local-llm` provides Ollama and LM Studio presets. `[Tokedex local-llm package]`

**Group 3 adaptation:** Our router must support at least one hosted API and at least one local engine, as the proposal requires. `[Group 3 walkthrough 3.1–3.3]`

**Plain requirement:** Where a deployment is an Ollama or OpenAI-compatible local server, the system shall allow it to be a candidate only if the administrator explicitly authorised its address.

## C. Ranking and selection requirements

### C1. Skip for now: large built-in benchmark router set

**Observed in Tokedex:** Built-in routers rank by Intelligence Index, cost per task, time per task, and combinations like cheapest model above an intelligence floor. `[Tokedex router docs]`

**Group 3 adaptation:** Do not copy the full set. Use the idea of “filter, then rank”, but rank with our own estimates: predicted quality, cost, latency, and privacy fit. `[Group 3 walkthrough sections 8–9]`

### C2. Adapt: deterministic choice

**Observed in Tokedex:** Strategies keep model order on ties and can explain why models were included or excluded. `[Tokedex router docs]`

**Plain requirement:** When two models are equally good under the policy, the system shall choose using a stable rule, such as lower expected latency then deployment ID.

### C3. Adapt: explain the decision

**Observed in Tokedex:** Router explanations show which models passed, which failed, and what facts were used. `[Tokedex router docs]`

**Group 3 adaptation:** Store a redacted decision log: why each model was excluded, estimates, chosen model, and timings. No raw prompt text in routine logs. `[Group 3 walkthrough FR-15]`

**Plain requirement:** After each routing decision, the system shall record an explainable, redacted summary of the decision.

## D. Reliability requirements

### D1. Keep: classify failures before retrying

**Observed in Tokedex:** Errors are classified for direct-route failover; some failures are eligible for fallback and others are not. `[Tokedex engine/src/router/classify.ts]`, `[Tokedex compiled-groups.ts]`

**Plain requirement:** When a model call fails, the system shall decide whether the failure is safe and eligible for another attempt before retrying.

### D2. Adapt: bounded fallback

**Observed in Tokedex:** Fallback rules, maximum attempts, and failure classes are part of the compiled routing configuration. `[Tokedex AGENTS.md]`, `[Tokedex router-strategies.v1.json]`

**Group 3 adaptation:** Use a finite attempt allowance and remaining deadline. `[Group 3 walkthrough ROUTE]`

**Plain requirement:** While handling a failed attempt, the system shall not exceed the request’s attempt allowance or deadline.

### D3. Adapt: health/circuit breaker

**Observed in Tokedex:** Tokedex has key cooldowns, key failure scopes, and shared health state. `[Tokedex engine/src/router/*]`

**Group 3 adaptation:** Our project needs health tracking and circuit breakers, but a simple version is enough. Store health events and exclude deployments whose breaker is open. `[Group 3 walkthrough FR-12]`

**Plain requirement:** When a deployment has an open circuit breaker, the system shall exclude it until its cooldown ends.

## E. Cost and privacy requirements

### E1. Keep: conservative spend reservation

**Observed in Tokedex:** The gateway has spend ledgers, budgets, alerts, and unwritten spend state. `[Tokedex compose.yaml]`, `[Tokedex README]`

**Group 3 adaptation:** Use our proposal’s reservation model: reserve conservatively before dispatch and reconcile after the result. `[Group 3 walkthrough FR-10]`

**Plain requirement:** Before dispatching a request, the system shall reserve enough budget to cover the worst expected cost of that attempt.

### E2. Adapt: privacy as a hard filter

**Observed in Tokedex:** Tokedex is self-hostable and can route to local models, but it does not present privacy/data-location as a router input in the same way our proposal does. `[Tokedex README]`, `[Tokedex local-llm package]`

**Group 3 adaptation:** This is one of our project’s main differences. A deployment must carry a data-location attribute, and a policy must be able to say “on-premises or in-country only”. `[Group 3 walkthrough FR-04, section 3.7]`

**Plain requirement:** When a policy restricts where data may go, the system shall exclude any deployment whose location is not allowed.

### E3. Adapt: local cost is not zero

**Group 3 rule already present:** A local model has no API bill, but it has electricity/hardware/time cost. Do not silently set it to zero. `[Group 3 walkthrough 3.2]`

**Plain requirement:** Where a deployment is local, the system shall use an explicit cost basis instead of assuming zero cost.

## F. What not to copy

- Do not copy Tokedex’s full catalogue pipeline.
- Do not copy the dashboard, teams, SSO, Slack/email alerts, or full CLI unless time allows.
- Do not copy all supported dialects. One shared client API is enough.
- Do not copy provider key cooldown replication across multiple replicas. We can start with one process.
- Do not call Tokedex “our router” in the report. It is an inspiration and comparison point only.

## Summary table

| Tokedex feature | Decision for Group 3 | Reason |
|---|---|---|
| One gateway interface | Keep | Matches our API plan |
| Gateway auth/access rules | Keep | Needed before routing |
| Compiled model catalogue | Adapt | Use small DB/config instead |
| Capability fidelity | Keep | Strong safety rule |
| Built-in AA routers | Skip / adapt idea only | Our router should use prompt-aware signals |
| Ranking by AA facts | Adapt | Use our own estimates and evidence |
| Key health + cooldown | Adapt | Simple circuit breaker is enough |
| Bounded fallback | Keep | Needed for reliability |
| Spend ledger | Adapt | Proposal already requires reservations |
| Dashboard/teams/SSO | Skip | Too large for FYP |
| Local model presets | Keep idea | Ollama/OpenAI-compatible support is in scope |
| Privacy/data-location routing | Add from our proposal | Main difference from Tokedex |
