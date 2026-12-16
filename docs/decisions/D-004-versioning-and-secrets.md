# D-004: Versioned data and secrets outside the database

## Status
Accepted

## Date
2026-12-16

## Decision
Model definitions, prices and policies are immutable versions. Provider keys live in a protected store and are referenced by name; they are never stored in the registry or printed in logs.

## Why
Old attempts must keep pointing at the price and policy that actually applied. Versioning also makes the defence answer clear: we can show exactly which rule set produced a decision. Keeping secrets out of the database and logs protects keys during testing.

## What we rejected
- **Overwriting prices and policies:** destroys history.
- **Storing keys in a table:** high leak risk.
- **Hard-coding model facts in runtime code:** hard to version and easy to get stale.

## What this affects
- `docs/architecture/codebase.md`
- `plan/work-units/phase-1.md`
- `plan/work-units/phase-2.md`

## Revisit if
The team chooses a managed secret service later. The reference-based design already allows that without changing the database schema.
