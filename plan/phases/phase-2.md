# Phase 2 — Money and reliability

## Outcome to prove

A hosted deployment can be registered safely, spend is reserved before a call, and a failure falls back within bounds without unsafe retries.

## Work units

`../work-units/phase-2.md` — T2.1 to T2.4.

## Gate checklist

- [ ] All work units accepted
- [ ] Timeout triggers fallback within the attempt limit
- [ ] Circuit breaker opens and excludes the failed deployment
- [ ] Uncertain spend stays reserved after timeout or missing usage
- [ ] No unsafe retry, no stream splicing after first byte
- [ ] Secret-in-logs check passes (D-004)

## Supervisor consult

Budget for the capped hosted test call, and the retry/breaker thresholds (R1).

## Capacity guidance

Normal mode. Do not absorb the Phase 3 evidence track yet.

## Depends on

Phase 1 gate closed.

## Gate result

Status: **Open**.
