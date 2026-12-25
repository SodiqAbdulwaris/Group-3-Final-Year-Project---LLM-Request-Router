# Architecture and design decisions

```mermaid
flowchart LR
    C[OpenAI client] --> A[FastAPI gateway]
    A --> P[Prompt features and suitability]
    P --> F[Filter and rank deployments]
    F --> L[(PostgreSQL spend ledger)]
    L --> H[OpenAI-compatible adapter]
    H --> O[Local inference engine]
    H --> V[Hosted provider]
    H --> L
    A --> D[Redacted decisions and operator dashboard]
    E[Offline training and replay] --> P
```

## Keep the gateway small

Python 3.12 and the existing FastAPI entry point let one team run the gateway and offline research tools with one lockfile. Pooled asynchronous HTTP and PostgreSQL connections overlap I/O. Model weights and GPU scheduling stay in inference servers such as Ollama, llama.cpp, LM Studio, or vLLM. An OpenAI-compatible local server can serve GGUF or safetensors using its own tooling. The router integrates through the configured server URL and model identifier.

The worker bounds body size, body-read time, concurrent requests, deployment concurrency, response size, and fallback attempts. CPU work for the optional predictor runs in a thread with a bounded input and index. Use separate processes or replicas to scale CPU-heavy routing. Configure PostgreSQL connection capacity for up to ten connections per worker. The global budget row intentionally serializes accounting mutations briefly. Load test that transaction path and your specific deployment mix before increasing ingress concurrency.

## Select an eligible deployment

The policy borrows eligibility before ranking, stable tie-breakers, bounded failover, and observable decisions from the team's [Tokedex branch notes](https://github.com/SodiqAbdulwaris/Group-3-Final-Year-Project---LLM-Request-Router/tree/re/tokedex-routing-study/docs/re/tokedex-routing-study), reviewed at `d540b8f`. The implementation follows the group's prompt-aware direction. It runs local task classification and optional per-deployment scoring, filters the candidate registry, then ranks eligible deployments using the selected routing mode and stable tie-breakers.

The versioned JSON registry is an operator-controlled allowlist. Clients cannot supply endpoints, credentials, or deployment classifications. The gateway forwards to the configured endpoint with redirects disabled. Hosted endpoints require HTTPS and a configured credential reference. Install local engines on trusted networks. A local-only policy depends on correct deployment labeling and on the engine's downstream data behavior. Keep local model serving offline or restrict its egress if your privacy policy requires it.

Token estimation counts UTF-8 bytes and adds per-message framing. This conservative proxy can reject usable long requests and can still miss custom provider framing. Configure each deployment with its **effective** serving context, output limit, adapter settings, and actual pricing. The gateway returns an explicit refusal when qualifiers leave the candidate set empty.

### Automatic and budget routing

Both policies share capability, location, context, circuit, deadline, hard quality floor, and spend filters. Automatic routing adds an advisory score target of 0.50 for quick requests, 0.65 for standard work, or 0.80 for complex work. The local difficulty heuristic considers task class, evidence of multi-step work, input size and conversation length. A short arithmetic request need not receive the same treatment as a debugging or proof prompt.

Auto chooses the cheapest model meeting the target for learned scores and operator priors. Raw benchmark scores use a different rule: a model qualifies if it is within 15 points of the best comparable benchmark score for quick work, eight points for standard work, or three points for complex work. When those rules yield no preferred model, the fallback considers models within three points of the strongest result in the largest comparable evidence group. If comparable evidence is insufficient, it chooses the cheapest eligible candidate. Models with an observed advantage can therefore handle demanding work while routine work can use a smaller model. Budget mode skips the advisory target and ranks by estimated cost, estimated latency, suitability, and stable deployment ID. A caller can still supply a stricter spend limit or a hard quality floor in either mode.

The default evidence order is a version-matched learned estimate where configured, an operator's task-specific prior, an exact-model task benchmark, then a general operator prior. The shipped catalog includes native benchmark scores for three pinned open models. Those scores are task-level evidence with explicit source labels, not calibrated estimates for an individual prompt. The selector avoids comparing near-best scores across unrelated benchmark, metric or revision groups. Registry priors and benchmark results remain distinguishable in the audit and UI. Keep exact, versioned model IDs and validate the close-call margin on your own data.

The offline learned predictor shares task classification and ranking with serving. The live gateway avoids a second model call to decide where a prompt should go. This keeps routing local and predictable, especially for private requests. On a shared gateway, the same public benchmark catalog is available to each workspace. The installation-specific learned artifact belongs to the operator-managed registry because deployment IDs in unrelated workspaces can collide.

The current gateway handles text chat and text benchmark evidence. A separate image-generation endpoint would need modality checks, image-specific score sources, and per-image pricing. Text benchmarks do not inform image routing in this version.

## Keep fallback accountable

The reservation uses the deployment's configured context allowance at its input price plus the requested output allowance at its output price. The ranking estimate uses the request's estimated input size. Tariffs support fractional USD micros per token. Each charge is rounded up to a full micro. Known or potentially billed costs from a failed attempt remain part of the request's allowance. Recalculation checks the remaining time, candidates, health, privacy, capability, and budget before each fallback.

| Provider result | Gateway treatment |
| --- | --- |
| Success with usage | Reconcile using the pinned attempt tariffs |
| Success without usable usage | Return the answer and hold the reservation for reconciliation |
| Connect failure or pool timeout before dispatch | Settle at zero, then try another eligible deployment |
| Transient status, read timeout, interrupted response, or invalid success payload | Hold possible charges and try an eligible alternative within the remaining allowance |
| Credential or model routing error (401, 403, 404) | Mark deployment failure, settle the rejected attempt at zero and allow an eligible alternative |
| Other upstream rejection | Report failure, with no fallback |
| Crash after reservation | Keep the pending attempt and its reservation until the operator has billing evidence |

The charge rules assume ordinary token-priced chat calls. Provider fees, hidden billable work absent from usage, output limit violations, and price drift can invalidate a reservation. Configure provider-side spending caps and alert on ledger freezes or old reservations. An actual charge above its reservation is stored and freezes new dispatch in every worker until reviewed. The freeze preserves historical breaches and recorded costs. The deployment guide covers restoring admission after correcting the underlying issue.

Breaker and latency state live in each process. Repeated transit or provider availability failures open the circuit. A single half-open probe per worker tests recovery after cooldown. An already completed response from an older circuit epoch cannot close a newer circuit. Replicas coordinate spend in PostgreSQL and can temporarily disagree about provider health.

## Store enough to operate the system

PostgreSQL keeps the shared budget, attempts and redacted request decisions. The ledger atomically reserves funds before dispatch and commits attempt settlement together with budget changes. Decision records store candidate estimates, exclusions, and policy revision. The registry digest covers thresholds, deployment settings, and the artifact revision when present. Attempts retain model ID, price, timing, outcome, and usage. The app excludes prompt and completion text, upstream error bodies, headers, provider keys, and raw DB exception messages from routine logs.

The dashboard reports up to the latest 10,000 requests and attempts with ledger totals covering the database's lifetime. It uses a separate operator key. Decisions record predictions. Measured quality and calibration come from controlled replay, with commands in the evaluation guide. Workspaces have separate management identities and revocable gateway keys. The gateway shares its connection pool while routing each request through one workspace registry. Use TLS and per-key rate limits at ingress when serving multiple parties.

The proposal's schema was reduced to the tables required for live operations. The ordered registry supplies policy and deployment settings. Attempts pin prices at dispatch. Evaluation manifests store dataset and split provenance offline. This keeps the request path independent of research data downloads and model training.


## Separate workspace and gateway credentials

An operator provisions each workspace. The workspace manager can configure preset hosted deployment endpoints and issue or revoke gateway keys. A gateway key authorizes inference and route previews for that workspace. The API verifies its digest on every request and fetches the scoped registry via a revision-keyed cache. A registry change advances its revision so later requests see replacements and removals across replicas. The bootstrap registry has its own distinct client key.

Provider secrets use authenticated encryption under an installation key and are decrypted for server-to-provider calls. The Streamlit session holds only the credentials the user enters. The React inspector renders an allowlisted route preview and receives no secrets or prompts. Keep separate API and UI containers so the data path runs without frontend dependencies.

Workspace reservation and settlement update both workspace and global budget rows in one PostgreSQL transaction. A measured charge above its reservation freezes the affected workspace and increments the shared breach counter. A static-registry breach freezes the shared ledger. The global cap guards subsequent admissions in either case.
