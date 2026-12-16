# API contract

Status: **Proposed for T0.2**. Do not treat it as frozen until the team lead and team agree in Phase 0.

## Main endpoint

```http
POST /v1/chat/completions
Authorization: Bearer <client-key>
Content-Type: application/json
```

```json
{
  "model": "router-auto",
  "policy": "P-standard-v3",
  "messages": [
    {"role": "user", "content": "..."}
  ],
  "max_tokens": 600
}
```

- `model: "router-auto"` is the proposed way to ask the router to choose.
- `policy` is optional; a default policy may be attached to the client key.
- The rest stays OpenAI-compatible so existing client code works.

## Success response

Use the normal OpenAI Chat Completions response body. Add a correlation ID header:

```http
X-Correlation-ID: c-0001
```

## Health endpoint

```http
GET /healthz
```

Returns service readiness without touching a provider.

## Monitoring endpoint

```http
GET /v1/monitoring/summary
```

Read-only. Returns counts, health, reservation totals, calibration summary and latency. No raw prompts, no credentials.

## Error shape

```json
{
  "error": {
    "type": "infeasible",
    "message": "No deployment satisfies the declared policy.",
    "correlation_id": "c-0003",
    "reasons": {
      "privacy": 3,
      "capability": 2,
      "health": 1,
      "insufficient_evidence": 1
    }
  }
}
```

## Error types

| Type | Meaning |
|---|---|
| `validation` | Bad payload or forbidden endpoint; nothing routed |
| `authentication` | Missing or wrong client key; nothing routed |
| `infeasible` | No deployment satisfies the policy; no model called |
| `budget` | Reservation failed before dispatch |
| `execution` | Model failed and recovery was not allowed |
| `exhausted` | Attempt allowance used up |
| `cancelled` | Caller cancelled |

How much reason detail goes to the client is still an open decision. The full exclusion record stays in the admin log.
