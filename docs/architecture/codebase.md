# Codebase layout

This is the proposed layout for the Python + React stack. It is a map, not a contract; change it through a decision note if a better layout appears.

```text
reqroute-project/
  backend/
    src/reqroute/
      main.py                 # app entry point
      config.py               # environment/config loading
      api/
        routes.py             # /v1/chat/completions, /healthz
        schemas.py            # request/response/error shapes
        errors.py             # error types and correlation ID
      domain/
        models.py             # internal request, policy, estimate types
        routing/
          filters.py          # capability, context, privacy, health, budget
          selector.py         # cheapest feasible + tie-break
          fallback.py         # bounded reattempt rules
        evidence/
          embed.py            # sentence embedding
          index.py            # exact k-NN
          classify.py         # task and capability needs
          predict.py          # quality estimate + insufficient evidence
        accounting.py         # reservation and reconciliation
        health.py             # breaker states and health events
      adapters/
        ollama.py
        openai_compatible.py
      storage/
        db.py                 # connection/session
        migrations/           # schema versions
        registry.py           # model/price/policy lookups
        records.py            # request, attempt, reservation, estimate writes
      security.py             # endpoint authorisation / SSRF rules
      logging.py              # redacted decision records
    tests/
      unit/
      integration/
      faults/
    pyproject.toml
    alembic.ini               # if we use Alembic for migrations
  frontend/
    src/
      app/                    # pages
      components/             # small UI pieces
      api/                    # calls to the monitoring API
      styles/
    package.json
    vite.config.ts            # if Vite is chosen
  docs/
    decisions/
    assumptions/
    architecture/
    evaluation/
    defence/
    re/
  plan/
    process/
    phases/
    work-units/
    risks.md
  data/
    raw/                      # never commit licensed data
    processed/
    splits/
  results/
    replay/
    pilot/
    failures/
  README.md
```

## Rules for placing code

- If it decides which model wins, it goes in `domain/routing/`.
- If it guesses quality or task type, it goes in `domain/evidence/`.
- If it talks to a provider, it goes in `adapters/`.
- If it writes or reads a database table, it goes in `storage/`.
- If it is a UI view, it goes in `frontend/` and reads only monitoring endpoints.

## What is deliberately absent

No separate microservices, Redis, message queue, vector database, SSO or public admin portal in version one. These are extensions, not missing core features.
