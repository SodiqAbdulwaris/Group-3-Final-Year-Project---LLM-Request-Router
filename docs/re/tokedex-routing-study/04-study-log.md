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

## Session 2 — full walkthrough check

Date: 2026-12-16

### What we did

- Read all 14 sections of `docs/System Walkthrough - How the Router Works.md`, including the failure tables, predictor chapter, open decisions and requirement map. `[Group 3 walkthrough]`
- Checked the first-pass Tokedex study notes against it.
- Added `05-walkthrough-check.md` with a plain-language requirements summary, a Tokedex-vs-walkthrough comparison, and corrections to the first pass.

### Findings

1. The walkthrough is a design document, not a result. Its example numbers are invented and it states that no benchmark exists yet.
2. It already contains a full requirement set (FR-01 to FR-20). Our earlier “adapt from Tokedex” list should be read as a comparison, not as the source of truth.
3. The classifier produces features and capability needs; it does not choose the model.
4. The selector chooses the cheapest model that passes the quality floor, cost cap and deadline.
5. The evidence index is over requests, not models. Adding a model adds an outcome column; it does not rebuild the prompt index.
6. Hard rules, uncertainty and safety are stronger here than in the first-pass notes: no silent downgrade, no unsafe retry, no stream splicing, and uncertain spend stays reserved.
7. Privacy is already a hard filter in FR-04; the real open decision is how to store and enforce the data-location attribute.
8. Logging feeds offline calibration only. There is no online learning in version one.

### Decisions made

- Use the walkthrough's `[Draft]`, `[Extension]` and `[Open decision]` tags when writing team-facing notes.
- Keep Tokedex as a comparison point, not as the design source.
- Do not turn section 13 recommendations into requirements until the team records them.

### Still unknown / next checks

- The team's `decisions/` notes are not in this docs folder, so some open decisions may already be settled elsewhere.
- The DOCX proposal and slides were not re-read in this session.
- No new benchmark numbers were produced.

### Next session tasks

1. Pick the open decisions that affect version one (S3, A2, R1 and P7 first) and draft short decision notes.
2. Write the Tokedex-vs-Group-3 route path table using the walkthrough's 17-step flow.
3. Draft the no-key benchmark plan around the walkthrough's NFR targets.
