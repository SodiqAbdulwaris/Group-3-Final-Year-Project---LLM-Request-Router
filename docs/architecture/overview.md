# System overview

## One sentence

The router is one Python service that checks a request, filters models, estimates which remaining models are suitable, chooses the cheapest feasible one, calls it, and records what happened.

## Modules

| Module | Question it answers | Does not do |
|---|---|---|
| API | Is the caller allowed, and is the request valid? | Choose a model |
| Registry | What models, prices, policies and deployments exist? | Make routing decisions |
| Filter | Which models are physically or legally allowed? | Guess quality |
| Evidence | What do similar past prompts tell us? | Call providers |
| Predictor | How good is each candidate likely to be? | Execute calls |
| Selector | Which candidate wins under the policy? | Predict quality |
| Accountant | How much budget is reserved and spent? | Judge quality |
| Executor/adapters | How do we call Ollama or a hosted API? | Choose the model |
| Health | Which deployments are currently failing? | Predict quality |
| Decision log | What happened, without raw prompts? | Train online |

The separation matters because the project claim is about routing. If one module does everything, we cannot measure or explain the claim.

## Request flow

```text
API auth + validation
  -> registry lookup
  -> hard filters
  -> task classification and capability needs
  -> embedding and similar-past-request retrieval
  -> quality / cost / latency estimates
  -> feasible set and cheapest-feasible choice
  -> budget reservation
  -> adapter call
  -> reconcile / fallback / decision log
  -> response or explicit error
```

A fallback is a new trip through the same path with the remaining budget and deadline. It is not a continuation of the first attempt.

## Boundaries to protect

- The frontend never sits in the routing path; it only reads summaries.
- Raw prompt text is not written to routine logs.
- Provider keys are referenced by name, never embedded in registry rows.
- The predictor cannot relax a hard filter.
- Test outcomes are not used to fit the classifier, index or calibration.

See D-003 and D-004 for the reasoning.
