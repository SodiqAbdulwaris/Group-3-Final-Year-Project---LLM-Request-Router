# Phase 2 work units

## T2.1 — Hosted OpenAI-compatible adapter with protected secret reference

- **Description:** Add one hosted adapter using a secret reference, not a key in the registry.
- **Acceptance:** hosted deployment registered and testable without printing key; adapter returns explicit usage and error info; endpoint authorisation still applies.
- **Verification:** `pytest -q`; one capped test call if approved; secret-in-logs check
- **Dependencies:** P1 · **Files:** `backend/src/reqroute/adapters/openai_compatible.py`, `.env.example`
- **Owner:** Waris · **Scope:** M

## T2.2 — Budget reservation, reconciliation and held uncertain spend

- **Description:** Runtime tables and transaction logic for reserving conservative spend before dispatch and reconciling after.
- **Acceptance:** reservation uses input/output caps and fails before dispatch if unaffordable; known usage replaces reservation; timeout or missing usage leaves reservation held.
- **Verification:** `pytest -q` with concurrent reservation test and timeout case
- **Dependencies:** T2.1 · **Files:** `backend/src/reqroute/domain/accounting.py`, `backend/src/reqroute/storage/`
- **Owner:** Maryam · **Scope:** M

## T2.3 — Health tracking and closed/open/half-open breaker

- **Description:** Record health events and block deployments whose breaker is open; allow bounded half-open probes.
- **Acceptance:** qualifying failures open breaker at agreed threshold; open deployment excluded by hard filter; half-open allows only agreed probe count.
- **Verification:** `pytest -q` state-transition tests
- **Dependencies:** T2.2 and R1 decision from T0.1 · **Files:** `backend/src/reqroute/domain/health.py`
- **Owner:** Solomon + Maryam · **Scope:** M

## T2.4 — Bounded fallback with rechecks and safety rules

- **Description:** On eligible failures, re-run filters with remaining budget/deadline and try another deployment; never splice or retry unsafe calls.
- **Acceptance:** retry only for approved failure list; each attempt consumes allowance and rechecks hard rules; stream after first byte and unsafe-retry case return explicit errors, not a second call.
- **Verification:** `pytest -q` timeout, unsafe-retry and interrupted-stream tests
- **Dependencies:** T2.3 · **Files:** `backend/src/reqroute/domain/routing/fallback.py`, `backend/src/reqroute/adapters/`
- **Owner:** Solomon + Waris · **Scope:** M
