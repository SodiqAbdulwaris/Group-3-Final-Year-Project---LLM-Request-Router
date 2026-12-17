# 1. Plain-language map of Tokedex

## What Tokedex is

Tokedex is a gateway: one place that client apps and coding agents talk to, instead of talking directly to every AI provider. It can call hosted providers like OpenAI or Anthropic, and it can also call local OpenAI-compatible servers such as Ollama and LM Studio. `[Tokedex README]`, `[Tokedex local-llm package]`

Public source: <https://github.com/ArtificialAnalysis/Tokedex>. Our notes are based on that repository.

It has two main jobs:

1. **Manage access and cost**: sign-in, API keys, budgets, teams, dashboards, usage tracking.
2. **Route requests**: choose which model/deployment should answer a request, and move to another one when a model fails.

Our study is mostly about job 2.

## The big picture

A request goes through these stages:

```text
Client app or coding agent
        |
        v
Gateway: check key, read request, apply rules
        |
        v
Engine: work out which model group / router is being called
        |
        v
Admission: remove models that cannot handle the request
        |
        v
Ranking: order the remaining models using strategy facts
        |
        v
Key and health check: pick a working provider key / deployment
        |
        v
Call the model
        |
        v
If it fails: classify the failure, maybe try another model
```

The important boundary is that the gateway handles HTTP, login, logs, and storage, while the engine handles routing. The SDK and gateway both use the same engine. `[Tokedex AGENTS.md]`

## How Tokedex chooses a model

### A. It first resolves the address

A client sends a model name such as `aa/fastest` or a normal provider model name. Tokedex maps that name to an internal target. If the target is disabled or missing, the request stops. `[Tokedex engine.ts]`, `[Tokedex compiled-groups.ts]`

In simple terms: **“Which door did the caller knock on?”**

### B. It checks capability routing

If the request needs something the current API format cannot carry, Tokedex may send it to a different but related group that can handle it. Example: a PDF input on a Chat Completions route may need a native API that understands files. `[Tokedex compiled-groups.ts#routed]`

In simple terms: **“This door cannot read that kind of input; send it to the door that can.”**

### C. It checks whether a transport is available

Some model aliases have more than one possible transport. If the normal transport has no ready key or cannot serve a requested feature such as hosted web search, Tokedex may choose an alternate transport. `[Tokedex compiled-groups.ts#availableTransport]`

In simple terms: **“If the usual road is closed, use the prepared alternative road.”**

### D. It removes models that cannot serve the request

Before choosing, Tokedex checks things like:

- Does the requested provider pin allow this provider?
- Does the caller have access?
- Does the deployment have a ready credential?
- Can the dialect/API carry the requested capability?
- Is this a follow-up turn that must stay on the same serving target?

If none qualify, it refuses rather than sending the request somewhere unsafe. `[Tokedex compiled-groups.ts]`, `[Tokedex AGENTS.md capability fidelity]`

In simple terms: **“Remove anything that is not allowed or not able.”**

### E. It ranks the remaining models

For router-style model groups, Tokedex uses strategies. The strategies are simple pipelines: filter by facts, then sort by facts. Examples:

- Highest Artificial Analysis Intelligence Index.
- Cheapest cost per task.
- Fastest time per task.
- Cheapest model with Intelligence Index at least 40/50.
- Custom strategies using filters and sorts. `[Tokedex router docs]`, `[Tokedex router-strategies.v1.json]`

In simple terms: **“Among the models left, sort by score, price, or speed, then pick the first one.”**

Tokedex does **not** classify prompt difficulty for this ranking. It uses catalogue facts and request features/capabilities. `[Observed in Tokedex router docs and engine code searched so far]`

### F. It checks health and keys

Tokedex tracks provider key health. A bad key can be cooled down. Failures are scoped to a key slot, route, or rate limit. Health can be shared between replicas. `[Tokedex engine/src/router/health-state.ts]`, `[Tokedex engine/src/router/failure-scope.ts]`, `[Tokedex engine/src/router/key-cooldown-policy.ts]`

In simple terms: **“Do not keep using a broken key or broken route.”**

### G. It executes and falls back

During execution, Tokedex classifies failures. Some failures can move to the next model/provider; others go straight back to the client. Fallback targets and the maximum number of attempts are part of the compiled configuration. `[Tokedex engine/src/router/classify.ts]`, `[Tokedex compiled-groups.ts]`

In simple terms: **“Try again only when the failure is the kind we allow, and only up to a safe limit.”**

## Data Tokedex uses

Tokedex gets model/provider facts from its compiled catalogue. These include model IDs, provider bindings, endpoint settings, capabilities, prices/limits, and router definitions. Runtime code is not supposed to keep hand-written model price tables. `[Tokedex AGENTS.md]`

Important data locations:

- `typescript/catalogue/production/router-definitions.v1.json`
- `typescript/catalogue/production/router-strategies.v1.json`
- `typescript/catalogue/production/expected/compiled.v1.json`

## What Tokedex is good at

- Many providers and dialects.
- Careful capability handling.
- Provider pinning and access rules.
- Health-aware key use.
- Bounded retries/fallback.
- Dashboard, budgets, logs, team tools.
- Local model support through OpenAI-compatible endpoints.

## What Tokedex does not do for us

- It does not use prompt classification as its main router input.
- It does not score prompt difficulty.
- It does not choose based on similar past prompts.
- It does not have our project’s privacy rule as a main router input, although it can be self-hosted and users can choose local models.

Those four gaps are where our project can be different, if we can measure that the added intelligence is worth the extra time.
