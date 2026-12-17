# Tokedex routing study

Purpose: learn how Tokedex chooses models so Group 3 can build a simpler router that is easier to explain, prompt-aware, and possibly faster for the exact tasks in our project.

This is a **study branch**. It contains notes, not production code. We are looking at Tokedex as a public example, not copying its code.

## Source repository

- Tokedex on GitHub: <https://github.com/ArtificialAnalysis/Tokedex>

Everything we studied came from that public repository or from its local copy in this workspace. It is maintained by Artificial Analysis.

## Branch

- Branch: `re/tokedex-routing-study`
- Started from: `main`

## Plain-language question

Tokedex is a mature router. It does not read the prompt and guess how hard it is. It mainly uses published model facts and rules: model scores, prices, speed, capabilities, provider order, key health, and fallback rules.

Our project wants to add something Tokedex does not do: use the prompt itself, past scored requests, privacy rules, and local model availability to choose a model. This study helps us decide which Tokedex ideas are worth keeping and which ones we can leave out.

## What we are trying to learn

1. What information Tokedex uses before it chooses a model.
2. How it removes models that cannot serve a request.
3. How it ranks the remaining models.
4. How it handles failures and retries.
5. Which parts are useful for our project.
6. Which parts are too large or not needed for a student project.

## Method

We will study in four passes:

1. **Read the public explanation**: `README.md`, gateway docs, and AGENTS notes in the Tokedex repository.
2. **Map the route path**: follow one request from arrival to model choice and fallback.
3. **Write plain requirements**: describe Tokedex behavior as simple rules our teammates can understand.
4. **Compare with our design**: mark each rule as “keep”, “change”, or “skip”.

## Evidence rule

Every important note should say where it came from. Example:

- `[Tokedex README]` for product features.
- `[Tokedex router docs]` for built-in routers and strategies.
- `[Tokedex engine]` for the routing code path.
- `[Group 3 walkthrough]` for our own project design.

Do not write “Tokedex does X” unless we have seen it in the code or docs. If we are only suggesting something, write “We could…” or “Our project may…”.

## Files in this folder

- `01-plain-language-map.md` — how Tokedex works, in simple language.
- `02-software-requirements-to-adapt.md` — Tokedex behaviors written as simple requirements we may adapt.
- `03-other-routing-information.md` — whether information outside Artificial Analysis is useful.
- `04-study-log.md` — what we checked and what is still unknown.
- `05-walkthrough-check.md` — check of our first-pass notes against the full Group 3 walkthrough.

## Important caution

Tokedex is much bigger than our final-year project. “Borrow the idea” does not mean “copy the whole system”. Our advantage can be a smaller router that uses prompt-aware signals and strict constraints, if we measure it well.

Skipped for now: running the full Tokedex TypeScript build and benchmark. We have only run lightweight Python/Rust tests and started the Docker gateway to confirm it boots.
