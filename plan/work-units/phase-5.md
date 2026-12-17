# Phase 5 work units

## T5.1 — Monitoring view or export

- **Description:** Read-only view/export of active pool, health, reservations, aggregate quality, calibration and latency.
- **Acceptance:** shows units and sample counts; no raw prompts or credentials; decision logs exportable for report.
- **Verification:** manual review by team lead
- **Dependencies:** P2, P3 · **Files:** `backend/src/reqroute/monitoring/`, `frontend/src/`
- **Owner:** Kabiru · **Scope:** M

## T5.2 — Security checks

- **Description:** Verify SSRF checks, secret handling, endpoint authorisation and log redaction across the app.
- **Acceptance:** forbidden local/private endpoint rejected unless explicitly authorised; no secret in registry or logs; decision log has no raw prompt text.
- **Verification:** `pytest -q` security tests plus manual log scan
- **Dependencies:** T2.1, T1.3 · **Files:** `backend/tests/unit/test_security.py`
- **Owner:** Waris + Maryam · **Scope:** S

## T5.3 — Deployment and API documentation

- **Description:** Document install, configure, run, test and call with one hosted and one local deployment.
- **Acceptance:** quickstart works from clean machine; API examples match frozen T0.2 contract; cost and privacy assumptions stated plainly.
- **Verification:** teammate follows guide without help
- **Dependencies:** P2, T0.2 · **Files:** `README.md`, `docs/architecture/api-contract.md`
- **Owner:** Kabiru + Wahida · **Scope:** M

## T5.4 — Decision log and defence questions

- **Description:** Collect dated decisions, open decisions, limitations and likely defence answers in one place.
- **Acceptance:** every section 13 decision has a status; illustrative numbers separated from measured results; limitations stated honestly.
- **Verification:** supervisor or team lead review
- **Dependencies:** P4 · **Files:** `docs/decisions/`, `docs/defence/`
- **Owner:** Wahida + Solomon · **Scope:** S

## Ownership summary

| Member | Tracks | Backup for |
|---|---|---|
| Solomon | Lead, routing, prompt evidence | Wahida |
| Waris | Architecture, adapters, API, security | Maryam |
| Maryam | API, accounting, evaluation harness | Waris |
| Wahida | Data analysis, evaluation statistics, docs | Solomon |
| Kabiru | Frontend, deployment docs | Wahida |
| Adriel | Registry and data: versioned tables, config, seed scripts (proposed) | Waris |

Adriel's assignment is proposed in `docs/decisions/phase-0-proposals.md` and is not final until T0.1 agrees.
