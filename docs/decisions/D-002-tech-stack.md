# D-002: Python backend, React monitoring frontend

## Status
Accepted with scope limit

## Date
2026-12-16

## Decision
The backend will be Python. PostgreSQL will hold registry, request, reservation and evidence records. The frontend will be React, but only for a small read-only monitoring view/export. React is not in the request routing path.

## Why
Python matches the walkthrough's machine-learning tools: scikit-learn and sentence-transformers. PostgreSQL was chosen in the proposal for versioned data and transactional reservations. React is useful if we want a simple dashboard, but the assessment cares about routing evidence, not a large admin console.

## What we rejected
- **TypeScript backend:** would split the team from the ML work.
- **Full admin portal in React:** too large for six months and not a Must requirement.
- **Frontend in the hot path:** it would add overhead and create another failure point.

## What this affects
- `docs/architecture/codebase.md`
- `plan/work-units/phase-1.md`, `phase-3.md`, `phase-5.md`

## Revisit if
The supervisor requires a richer admin interface, or the team cannot maintain the React part alongside evaluation. In that case, keep Python and replace React with a static export.
