# Phase 1 work units

Assumed verification: `pytest -q` plus a manual HTTP request. Start only after the Phase 0 gate closes.

## T1.1 — Repo skeleton, config and test runner

- **Description:** Application package, config loading, logging format and minimal test suite.
- **Acceptance:** `pytest -q` passes with a smoke test; config loads DB URL, provider references and log level from environment; logging never prints prompts or credentials.
- **Verification:** `pytest -q`; start app and check `/healthz`
- **Dependencies:** P0 · **Files:** `backend/pyproject.toml`, `backend/src/reqroute/`, `backend/tests/`, `.env.example`
- **Owner:** Waris · **Scope:** S

## T1.2 — Registry schema and one authorised local deployment

- **Description:** Versioned registry tables and seed one local Ollama deployment with capability, context, price basis and policy.
- **Acceptance:** Model, Capability, Deployment, PriceVersion, PolicyVersion tables with migrations; non-authorised private endpoint rejected; price/policy changes create new versions.
- **Verification:** migration runs; seed script completes; forbidden endpoint test passes
- **Dependencies:** T1.1 · **Files:** `backend/src/reqroute/storage/`, `backend/src/reqroute/migrations/`, `scripts/seed_local.py`
- **Owner:** Waris + Maryam · **Scope:** M

## T1.3 — API endpoint with auth, validation and correlation ID

- **Description:** Agreed OpenAI-compatible endpoint with client-key check, payload validation and correlation ID on every response.
- **Acceptance:** valid request reaches router; missing/wrong key stops before routing; oversized or malformed payload returns validation error; every response carries correlation ID.
- **Verification:** manual calls for valid, unauthenticated and bad-payload cases
- **Dependencies:** T0.2, T1.1 · **Files:** `backend/src/reqroute/api/`, `backend/tests/unit/test_api.py`
- **Owner:** Maryam + Waris · **Scope:** M

## T1.4 — Hard filter and explicit infeasible result

- **Description:** Capability, context, privacy, health and preliminary affordability filters.
- **Acceptance:** missing capability/context excluded; deployment outside allowed data location excluded; empty candidate set returns explicit infeasible with no model call.
- **Verification:** `pytest -q` scenario tests per exclusion reason
- **Dependencies:** T1.2, T1.3 · **Files:** `backend/src/reqroute/domain/routing/filters.py`, `backend/tests/unit/test_filter.py`
- **Owner:** Solomon + Waris · **Scope:** M

## T1.5 — Static cheapest-feasible selection and one real Ollama call

- **Description:** Choose cheapest candidate using stored cost facts; call local deployment through adapter.
- **Acceptance:** cost order with latency then deployment ID tie-break; one real local request completes; decision log records choice and exclusions without prompt text.
- **Verification:** `pytest -q`; manual request to local Ollama
- **Dependencies:** T1.4 · **Files:** `backend/src/reqroute/domain/routing/selector.py`, `backend/src/reqroute/adapters/ollama.py`
- **Owner:** Solomon + Waris · **Scope:** M
