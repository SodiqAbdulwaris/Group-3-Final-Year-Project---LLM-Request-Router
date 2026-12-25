# Gateway API

## Client requests

Use `Authorization: Bearer <ROUTER_API_KEY>` and `Content-Type: application/json` on chat and route-preview requests. Configure an OpenAI client with the gateway's `/v1` base URL and model `auto`.

| Method and path | Purpose |
| --- | --- |
| `GET /v1/models` | Discover the `auto` alias |
| `POST /v1/chat/completions` | Route and generate one answer |
| `POST /v1/route` | Explain the best currently eligible deployment without dispatch or reservation |
| `GET /health` | Check process liveness |
| `GET /ready` | Check gateway startup and ledger connectivity |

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
| `X-Router-Privacy` | `default` or `local-only`. A local-only request can go only to an operator-registered local deployment. The global location allowlist still applies. |
| `X-Router-Deadline-Ms` | Dispatch and generation time allowance, from 100 ms to the configured maximum. Starts after body validation. A separate five-second body-read limit and storage I/O apply. |
| `X-Router-Max-Cost-Micros` | Attempt reservation cap across the request, in millionths of one US dollar. Must be at or below the server cap. For example, 20000 represents USD 0.02. |
| `X-Router-Quality-Floor` | Minimum estimated suitability probability from 0 to 1. Clients can raise the operator floor. |

The preview returns `selected`, `task`, `estimated_input_tokens`, `output_token_limit`, `policy_revision`, and candidate evidence, cost, reservation, estimated latency, and exclusion reasons. The preview captures per-worker health and request policy at evaluation time. Global budget admission happens atomically at dispatch, and both availability and remaining time can change before a subsequent completion.

## Errors

Errors are returned as `{"error":{"message":"…","type":"…","param":null,"code":"…"}}`. Upstream error bodies and invalid request excerpts stay out of the response.

| HTTP | Example condition |
| --- | --- |
| 401 | Missing or incorrect bearer key |
| 408 / 413 / 422 | Body read timeout, size limit, or unsupported payload or routing policy |
| 409 | No deployment satisfies hard constraints or minimum quality |
| 429 | Worker admission limit or no shared budget reservation |
| 502 / 504 | Upstream failure or deadline exhaustion |
| 503 | A deployment is busy or cooling down, or storage is unavailable |

The gateway applies its own bounded model fallback. For a single application-level attempt, disable SDK retries. Sending another completion request can incur additional charges.

## Operator access

Use `Authorization: Bearer <ROUTER_OPERATOR_KEY>`.

| Method and path | Purpose |
| --- | --- |
| `GET /ops` | Dashboard shell, with credentials entered in the tab |
| `GET /ops/summary` | Recent request and attempt aggregates, ledger totals, and per-worker health |
| `GET /ops/decisions/{request_id}` | Redacted request decision and associated attempt records |
| `GET /ops/unresolved` | Old unresolved attempts eligible for manual reconciliation |
| `POST /ops/unresolved/{attempt_id}/reconcile` | Close a reservation using documented provider usage or billing evidence |

Reconciliation accepts `{"actual_usd_micros": 123}`. It is single-settlement and available after five minutes to keep live work isolated from operator corrections. Use zero only when verified no charge or cost applies. A charge above the reservation is recorded as a breach and freezes new reservations pending operator review.
