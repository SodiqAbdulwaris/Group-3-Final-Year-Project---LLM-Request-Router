# 4. Study log

Use this file to record what we actually checked. Keep it short and factual.

## Session 1 — setup and first map

Date: 2026-12-16

### What we did

- Confirmed Tokedex is an LLM gateway/router from Artificial Analysis. `[Tokedex README]`
- Read the repository overview and architecture rules. `[Tokedex AGENTS.md]`
- Started the Docker gateway and confirmed `/readyz` returned OK. No provider keys were added.
- Ran lightweight checks:
  - Python SDK: core error and router tests passed.
  - Rust core library tests passed.
- Identified the main routing files:
  - `typescript/packages/engine/src/engine.ts`
  - `typescript/packages/engine/src/catalogue/compiled-groups.ts`
  - `typescript/packages/engine/src/router/`
  - `typescript/catalogue/production/router-definitions.v1.json`
  - `typescript/catalogue/production/router-strategies.v1.json`
- Read the Tokedex router documentation section on built-in routers and custom strategies.
- Read Group 3’s existing walkthrough to align the notes with our proposal. `[Group 3 walkthrough]`

### Findings so far

1. Tokedex routes mainly with compiled catalogue facts, strategies, capability checks, health, and fallback rules.
2. We found no prompt classifier or prompt difficulty scorer in the routing path we inspected.
3. Tokedex supports local OpenAI-compatible endpoints through `openai-compatible` and `local-llm` packages.
4. Tokedex has strong capability-fidelity rules: if a requested capability cannot be preserved, refuse instead of silently dropping it.
5. Our project’s likely advantage is prompt-aware routing plus privacy/data-location rules, not copying Tokedex’s full platform.

### Decisions made

- Branch name: `re/tokedex-routing-study`.
- Notes live in this folder inside the Group 3 project repository.
- Do not copy Tokedex code. Borrow ideas and write our own simpler design.

### Still unknown / next checks

- Exact ranking code in `@tokedex/provider-configuration/strategy` has not been read line by line.
- Full gateway HTTP path has not been traced.
- No benchmark numbers exist yet.
- Need to decide which extra signals enter version 1 of our router.
- Need to check how much of Tokedex’s dashboard/admin model is worth adapting for our frontend.

### Next session tasks

1. Trace one request through `compiled-groups.ts` more carefully and write a call-chain diagram in plain language.
2. Extract the exact filter/sort behavior from `router-strategies.v1.json` and the strategy code.
3. Write a side-by-side table: Tokedex route path vs Group 3 route path.
4. Draft a small benchmark plan that does not need provider keys.
