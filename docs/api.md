# Gateway API

## Client requests

Use `Authorization: Bearer <ROUTER_API_KEY>` and `Content-Type: application/json` on chat and route-preview requests. Configure an OpenAI client with the gateway's `/v1` base URL and model `auto`.

| Method and path | Purpose |
| --- | --- |
| `GET /v1/models` | Discover the `auto` alias |
| `POST /v1/chat/completions` | Route and generate one answer |
| `POST /v1/route` | Explain the best currently eligible deployment without dispatch or reservation |
| `GET /health` | Check process liveness |
| `GET /ready` | Check gateway startup and ledger connectivity. Returns 503 when the ledger cannot be checked promptly. |

A completion uses the Chat Completions response shape, including `choices`, returned deployment ID in `model`, and token usage when the adapter receives usable counters. The response's `X-Request-ID` is also the operator decision lookup key.

| Body field | Accepted value |
| --- | --- |
| `model` | `auto` |
| `messages` | 1–64 text messages with role `system`, `user`, or `assistant` |
| `max_tokens` or `max_completion_tokens` | One positive completion token limit, default 512 |
| `stream` | `false` or omitted |
| `temperature` | Optional number from 0 to 2 |
| `top_p` | Optional number above 0 and at most 1 |
| `response_format` | Optional `{"type":"text"}` or `{"type":"json_object"}` |

Fields outside this contract return a validation error. Tools, images, audio, schema-enforced structured output, and streaming require explicit adapter support to preserve capability fidelity. For JSON mode, include the instruction to emit JSON in the conversation, as required by some providers.

| Routing header | Semantics |
| --- | --- |
| `X-Router-Mode` | `auto` (default) adjusts an advisory suitability target to prompt difficulty. `budget` orders eligible candidates by estimated cost. The server can set its own default. |
| `X-Router-Privacy` | `default` or `local-only`. A local-only request can go only to an operator-registered local deployment. The global location allowlist still applies. |
| `X-Router-Deadline-Ms` | Dispatch and generation time allowance, from 100 ms to the configured maximum. Starts after body validation. A separate five-second body-read limit and storage I/O apply. |
| `X-Router-Max-Cost-Micros` | Attempt reservation cap across the request, in millionths of one US dollar. Must be at or below the server cap. For example, 20000 represents USD 0.02. |
| `X-Router-Quality-Floor` | Minimum estimated suitability probability from 0 to 1. Clients can raise the operator floor. |

The preview returns `selected`, `task`, `estimated_input_tokens`, `output_token_limit`, `policy_revision`, and candidate evidence, cost, reservation, estimated latency, and exclusion reasons. It also returns the selected `mode`, inferred `difficulty`, optional advisory `target_quality`, comparable `benchmark_score_margin`, and loaded benchmark catalog revision. The preview captures per-worker health and request policy at evaluation time. Global budget admission happens atomically at dispatch, and both availability and remaining time can change before a subsequent completion.

## Errors

Errors are returned as `{"error":{"message":"…","type":"…","param":null,"code":"…"}}`. Upstream error bodies and invalid request excerpts stay out of the response.

| HTTP | Example condition |
| --- | --- |
| 401 | Missing or incorrect bearer key |
| 408 / 413 / 422 | Body read timeout, size limit, or unsupported payload or routing policy |
| 409 | No deployment satisfies hard constraints or minimum quality |
| 429 | Worker admission limit (`router_busy`), shared budget denial (`global_budget_exhausted`), or workspace budget denial (`workspace_budget_exhausted`) |
| 502 / 504 | Upstream failure or deadline exhaustion |
| 503 | A deployment is busy or cooling down, or storage is unavailable |

The gateway applies its own bounded model fallback. For a single application-level attempt, disable SDK retries. Sending another completion request can incur additional charges.

## Operator access

Use `Authorization: Bearer <ROUTER_OPERATOR_KEY>`.

| Method and path | Purpose |
| --- | --- |
| `GET /ops/workspaces` | List workspace IDs and their budgets |
| `POST /ops/workspaces` | Create a workspace and issue its management key |
| `POST /ops/workspaces/{id}/rotate-management-key` | Replace the management key and return the new key once |
| `GET /ops/summary` | Recent request and attempt aggregates, ledger totals, and per-worker health |
| `GET /ops/decisions/{request_id}` | Redacted request decision and associated attempt records |
| `GET /ops/unresolved` | Old unresolved attempts eligible for manual reconciliation |
| `POST /ops/unresolved/{attempt_id}/reconcile` | Close a reservation using documented provider usage or billing evidence |

Reconciliation accepts `{"actual_usd_micros": 123}`. It is single-settlement and available after five minutes to keep live work isolated from operator corrections. Use zero only when verified no charge or cost applies. A charge above the reservation is recorded as a breach and freezes new reservations pending operator review.


## Developer workspaces

Workspace administration requires a configured PostgreSQL ledger and `ROUTER_CREDENTIAL_KEY` on the gateway. An operator creates a workspace with `POST /ops/workspaces` and JSON `{"name":"App team","budget_usd_micros":5000000}`. The response returns the workspace ID and a management key. Copy the key into a secret manager. Rotating the management key invalidates the previous key and preserves issued gateway keys.

Use `Authorization: Bearer <management_key>` for these endpoints.

| Method and path | Purpose |
| --- | --- |
| `GET /manage/workspace` | Read this workspace's budget, provider configurations, and gateway-key prefixes |
| `PUT /manage/providers/{id}` | Register or replace one connected deployment |
| `DELETE /manage/providers/{id}` | Remove a deployment from subsequent routing requests |
| `POST /manage/keys` | Create a gateway key with `{"label":"backend-production"}` and copy its value once |
| `DELETE /manage/keys/{id}` | Revoke a gateway key for subsequent requests |

Provider registration requires `provider`, `model`, `api_key`, `context_tokens`, both token rates in USD micros per token, and `latency_ms`. Optional fields are `max_output_tokens`, `quality` (a prior between 0 and 1), `task_quality` (optional overrides for code, math, reasoning, summarization, extraction, and writing), and `json_mode`. Provider names are `openai`, `anthropic`, `gemini`, `deepseek`, `zai`, and `alibaba` (the international Model Studio endpoint). Each name selects an operator-controlled hosted endpoint. Anthropic is adapted through its native Messages API for text chat, including system messages and usage, and its JSON capability remains disabled. Deployments with custom endpoints, including local engines, are configured by the operator in the server registry.

Use the generated **gateway key** in an OpenAI client pointed at the router's `/v1` base URL. The router authenticates the key on each request, loads the associated workspace registry, and forwards only to that workspace's eligible providers. The regular chat and route-preview contracts apply. Provider credentials and the management key stay in the gateway administration path. Chats are stateless at the API boundary. Clients supply any prior messages they want included.

Both the workspace cap and the installation-wide cap apply to dispatch. Request admissions reserve spend against both ledgers, including fallbacks. An observed cost above the reservation freezes the affected workspace and records the breach in the shared ledger. The shared cap continues to apply to all workspaces. Model and credential changes take effect on subsequent requests. Requests already admitted can finish.

### Calibrating a connection

Calibration measures a connected model on your own labelled prompts. Both endpoints take the management key.

| Method and path | Purpose |
| --- | --- |
| `PUT /manage/providers/{id}/calibrations/{run_id}` | Run, or read back, one calibration. `run_id` is a UUID you choose |
| `GET /manage/providers/{id}/calibrations/{run_id}` | Read its status and result |

```json
{"cases": [{"prompt": "Calculate 7 + 8. Reply with only the number.", "answer": "15"}],
 "max_output_tokens": 32, "max_cost_usd_micros": 100000}
```

- Send 4 to 32 distinct prompts of one task type (the example shows one). The provider receives them and may charge for them.
- A whole run has 100 seconds. A run that exceeds it fails, stores no score, and the calls already made are still charged.
- The run is refused before any call if the worst-case reservation exceeds `max_cost_usd_micros` or the per-request limit.
- A case passes when the reply completes and matches the answer. Case, surrounding emphasis or one pair of brackets, and a final period are ignored.
- The score is stored per connection and task, and is cleared when the connection is replaced.
- Without a floor, a score still replaces the prior when Auto ranks models. With `X-Router-Quality-Floor` (or a server floor), the router then picks the cheapest eligible connection whose score meets the floor, and returns 409 when none does.
- A connection with no calibration for that task still competes on its configured prior. Calibrate every connection you want compared.

A score from a handful of prompts is a rough estimate. See the [calibration evaluation](calibration-evaluation.md).
